// Command cicada-tailnet is Cicada's embedded Tailscale node (G132, ruling 51g).
//
// The backend starts it on the person's click and keeps it running while they stay signed in. It joins the person's
// own tailnet as its own device (a tsnet node: no Tailscale app, no system VPN) and does three things there:
//
//   - serves the backend's HTTP API on the node's HTTPS name (:443, Tailscale's certificate), forwarding the bytes to
//     the backend's loopback port, the same shape the person's own `tailscale serve` makes (the backend still binds
//     127.0.0.1 and still asks every caller for its token);
//   - forwards the sync door's port to the loopback door (sealed frames; the door proves its own peers);
//   - admits only devices of the Tailscale user who signed this node in: a WhoIs on every connection, before a byte
//     reaches the backend. A tagged device, a device shared in from another tailnet or an unknown caller is closed.
//
// It never funnels, never serves anything but those two forwards, and never reads the backend's state. Its own state
// (the node key) lives in --dir (0700), outside every bank. The backend talks to it over a unix socket (0600):
// GET /status, POST /login, POST /logout, and CONNECT <peer>:<port>, which opens a stream through this node to a device
// of the same user (a copy reaching its home's door, ruling 51g g2; the same admission as the forwards, from the dialling
// side). No TCP listener opens for it: the unix socket's file mode is who may dial. It exits when its stdin closes (the
// backend went away).
package main

import (
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"math/big"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"tailscale.com/client/local"
	"tailscale.com/envknob"
	"tailscale.com/logtail"
	"tailscale.com/tsnet"
)

type config struct {
	dir        string
	hostname   string
	controlURL string
	socket     string
	apiTarget  string // 127.0.0.1:<backend port>
	doorPort   int    // 0: no door forward
	doorTarget string // 127.0.0.1:<door port>
	apiPort    int    // 443 in production
	plainAPI   bool   // tests only: the testcontrol has no certificates
	scratchTLS bool   // a scratch tailnet only (a loopback control server): a self-signed certificate
}

// quiet is ruling 51g's line on what the node tells Tailscale: coordination and relays only. Log upload, the peer API
// and router port mapping are compiled out (tailnet/build-tags); these switches hold even in a build without them. No log upload (Tailscale's
// "no logs, no support" mode, which makes its log transport a no-op) and no port mapping on the person's router (UPnP,
// NAT-PMP, PCP: ruling 51f's "away from home" item, behind its own switch, off). Set before the node starts.
func quiet() {
	envknob.SetNoLogsNoSupport()
	envknob.Setenv("TS_DISABLE_PORTMAPPER", "true")
	logtail.Disable()
}

func main() {
	quiet()
	var c config
	flag.StringVar(&c.dir, "dir", "", "state directory (0700)")
	flag.StringVar(&c.hostname, "hostname", "cicada", "this device's name on the tailnet")
	flag.StringVar(&c.controlURL, "control-url", "", "control server (empty: Tailscale's; or a Headscale)")
	flag.StringVar(&c.socket, "socket", "", "control socket path")
	flag.StringVar(&c.apiTarget, "api", "", "the backend's loopback address, host:port")
	flag.IntVar(&c.doorPort, "door-port", 0, "the sync door's port (0: none)")
	flag.BoolVar(&c.scratchTLS, "scratch-tls", false, "scratch tailnets only: serve HTTPS with a self-signed certificate")
	flag.Parse()
	c.apiPort = 443
	if c.doorPort > 0 {
		c.doorTarget = fmt.Sprintf("127.0.0.1:%d", c.doorPort)
	}
	if err := c.check(); err != nil {
		log.Fatalf("cicada-tailnet: %v", err)
	}
	n := newNode(c, nil)
	if err := n.start(); err != nil {
		log.Fatalf("cicada-tailnet: %v", err)
	}
	// The backend holds our stdin: when it goes away, so do we.
	go func() {
		_, _ = io.Copy(io.Discard, os.Stdin)
		n.close()
		os.Exit(0)
	}()
	select {}
}

func (c config) check() error {
	if c.dir == "" || c.socket == "" || c.apiTarget == "" {
		return errors.New("--dir, --socket and --api are required")
	}
	if !isLoopback(c.apiTarget) {
		return errors.New("--api must be a loopback address")
	}
	if c.doorTarget != "" && !isLoopback(c.doorTarget) {
		return errors.New("the door must be on loopback")
	}
	if c.scratchTLS && !loopbackURL(c.controlURL) {
		return errors.New("--scratch-tls is for a scratch tailnet on this computer only")
	}
	return nil
}

func loopbackURL(raw string) bool {
	u, err := url.Parse(raw)
	if err != nil || u.Hostname() == "" {
		return false
	}
	if u.Hostname() == "localhost" {
		return true
	}
	ip := net.ParseIP(u.Hostname())
	return ip != nil && ip.IsLoopback()
}

func isLoopback(hostport string) bool {
	host, _, err := net.SplitHostPort(hostport)
	if err != nil {
		return false
	}
	ip := net.ParseIP(host)
	return ip != nil && ip.IsLoopback()
}

type node struct {
	c   config
	srv *tsnet.Server
	lc  *local.Client

	mu         sync.Mutex
	listening  bool
	listeners  []net.Listener
	httpsError string
	ctl        *http.Server
	ctlLn      net.Listener
	closed     bool
	logf       func(string, ...any)
}

func newNode(c config, logf func(string, ...any)) *node {
	if logf == nil {
		logf = func(string, ...any) {}
	}
	return &node{c: c, logf: logf}
}

func (n *node) start() error {
	if err := os.MkdirAll(n.c.dir, 0o700); err != nil {
		return err
	}
	_ = os.Chmod(n.c.dir, 0o700)
	n.srv = &tsnet.Server{
		Dir:        filepath.Join(n.c.dir, "state"),
		Hostname:   n.c.hostname,
		ControlURL: n.c.controlURL,
		Logf:       func(string, ...any) {}, // the backend's log never carries a node's chatter
		UserLogf:   n.logf,
	}
	if err := n.srv.Start(); err != nil {
		return err
	}
	lc, err := n.srv.LocalClient()
	if err != nil {
		return err
	}
	n.lc = lc
	if err := n.serveControl(); err != nil {
		return err
	}
	go n.listenWhenRunning()
	return nil
}

func (n *node) close() {
	n.mu.Lock()
	if n.closed {
		n.mu.Unlock()
		return
	}
	n.closed = true
	lns := n.listeners
	n.listeners = nil
	n.mu.Unlock()
	for _, ln := range lns {
		_ = ln.Close()
	}
	if n.ctl != nil {
		_ = n.ctl.Close()
	}
	_ = os.Remove(n.c.socket)
	if n.srv != nil {
		_ = n.srv.Close()
	}
}

// listenWhenRunning opens the two forwards once the node is signed in. The HTTPS listener needs MagicDNS and HTTPS
// turned on for the tailnet; until the person turns them on, it says why and tries again every 15 s.
func (n *node) listenWhenRunning() {
	for {
		n.mu.Lock()
		done := n.closed || n.listening
		n.mu.Unlock()
		if done {
			return
		}
		st, err := n.lc.StatusWithoutPeers(context.Background())
		if err == nil && st.BackendState == "Running" {
			if err := n.openListeners(); err != nil {
				n.mu.Lock()
				n.httpsError = err.Error()
				n.mu.Unlock()
			} else {
				n.mu.Lock()
				n.httpsError = ""
				n.listening = true
				n.mu.Unlock()
				return
			}
			time.Sleep(15 * time.Second)
			continue
		}
		time.Sleep(time.Second)
	}
}

func (n *node) openListeners() error {
	var api net.Listener
	var err error
	addr := fmt.Sprintf(":%d", n.c.apiPort)
	if n.c.plainAPI {
		api, err = n.srv.Listen("tcp", addr)
	} else if n.c.scratchTLS {
		api, err = n.scratchTLSListener(addr)
	} else {
		api, err = n.srv.ListenTLS("tcp", addr)
	}
	if err != nil {
		return err
	}
	lns := []net.Listener{api}
	if n.c.doorTarget != "" {
		door, err := n.srv.Listen("tcp", fmt.Sprintf(":%d", n.c.doorPort))
		if err != nil {
			_ = api.Close()
			return err
		}
		lns = append(lns, door)
		go n.forward(door, n.c.doorTarget)
	}
	go n.forward(api, n.c.apiTarget)
	n.mu.Lock()
	n.listeners = append(n.listeners, lns...)
	n.mu.Unlock()
	return nil
}

func (n *node) forward(ln net.Listener, target string) {
	for {
		conn, err := ln.Accept()
		if err != nil {
			return
		}
		go n.handle(conn, target)
	}
}

func (n *node) handle(conn net.Conn, target string) {
	defer conn.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	ok := n.admit(ctx, conn.RemoteAddr().String())
	cancel()
	if !ok {
		return
	}
	up, err := net.DialTimeout("tcp", target, 5*time.Second)
	if err != nil {
		return
	}
	defer up.Close()
	done := make(chan struct{}, 2)
	go func() { _, _ = io.Copy(up, conn); closeWrite(up); done <- struct{}{} }()
	go func() { _, _ = io.Copy(conn, up); closeWrite(conn); done <- struct{}{} }()
	<-done
	<-done
}

func closeWrite(c net.Conn) {
	if cw, ok := c.(interface{ CloseWrite() error }); ok {
		_ = cw.CloseWrite()
	}
}

// admit lets in only an untagged device of the user who signed this node in.
func (n *node) admit(ctx context.Context, remote string) bool {
	who, err := n.lc.WhoIs(ctx, remote)
	if err != nil || who == nil || who.Node == nil {
		return false
	}
	if who.Node.IsTagged() || !who.Node.Sharer.IsZero() {
		return false
	}
	st, err := n.lc.StatusWithoutPeers(ctx)
	if err != nil || st.Self == nil || st.Self.UserID.IsZero() {
		return false
	}
	return who.Node.User == st.Self.UserID
}

// --- the control socket ---------------------------------------------------------------------------------------

type status struct {
	State      string `json:"state"` // off | needs_login | starting | running
	AuthURL    string `json:"authUrl,omitempty"`
	DNSName    string `json:"dnsName,omitempty"`
	URL        string `json:"url,omitempty"` // https://<dnsName> once the API listens there
	HTTPS      string `json:"https"`         // pending | available | off
	HTTPSError string `json:"httpsError,omitempty"`
	Login      string `json:"login,omitempty"` // display only, for the person's own screen
	ControlURL string `json:"controlUrl,omitempty"`
	DoorPort   int    `json:"doorPort,omitempty"`
}

func (n *node) status(ctx context.Context) status {
	out := status{State: "starting", HTTPS: "pending", ControlURL: n.c.controlURL}
	st, err := n.lc.StatusWithoutPeers(ctx)
	if err != nil {
		return out
	}
	switch st.BackendState {
	case "NeedsLogin", "NeedsMachineAuth":
		out.State = "needs_login"
		out.AuthURL = st.AuthURL
	case "Running":
		out.State = "running"
	case "Stopped":
		out.State = "off"
	}
	if st.Self != nil {
		out.DNSName = strings.TrimSuffix(st.Self.DNSName, ".")
		if u, ok := st.User[st.Self.UserID]; ok {
			out.Login = u.LoginName
		}
	}
	n.mu.Lock()
	listening, herr := n.listening, n.httpsError
	n.mu.Unlock()
	switch {
	case listening && out.DNSName != "":
		out.HTTPS = "available"
		if n.c.plainAPI {
			out.URL = fmt.Sprintf("http://%s:%d", out.DNSName, n.c.apiPort)
		} else {
			out.URL = "https://" + out.DNSName
		}
		if n.c.doorTarget != "" {
			out.DoorPort = n.c.doorPort
		}
	case herr != "":
		out.HTTPS = "off"
		out.HTTPSError = herr
	}
	return out
}

func (n *node) serveControl() error {
	_ = os.Remove(n.c.socket)
	if err := os.MkdirAll(filepath.Dir(n.c.socket), 0o700); err != nil {
		return err
	}
	ln, err := net.Listen("unix", n.c.socket)
	if err != nil {
		return err
	}
	if err := os.Chmod(n.c.socket, 0o600); err != nil {
		_ = ln.Close()
		return err
	}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /status", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, n.status(r.Context()))
	})
	mux.HandleFunc("POST /login", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
		defer cancel()
		if st := n.status(ctx); st.State == "running" {
			writeJSON(w, st)
			return
		}
		if err := n.lc.StartLoginInteractive(ctx); err != nil {
			http.Error(w, "login did not start", http.StatusBadGateway)
			return
		}
		for ctx.Err() == nil {
			if st := n.status(ctx); st.AuthURL != "" || st.State == "running" {
				writeJSON(w, st)
				return
			}
			time.Sleep(200 * time.Millisecond)
		}
		writeJSON(w, n.status(context.Background()))
	})
	mux.HandleFunc("POST /logout", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
		defer cancel()
		_ = n.lc.Logout(ctx)
		n.mu.Lock()
		lns := n.listeners
		n.listeners, n.listening = nil, false
		n.mu.Unlock()
		for _, ln := range lns {
			_ = ln.Close()
		}
		go n.listenWhenRunning()
		writeJSON(w, n.status(ctx))
	})
	// CONNECT never reaches the mux (its request target is host:port, not a path).
	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodConnect {
			n.serveDial(w, r)
			return
		}
		mux.ServeHTTP(w, r)
	})
	n.ctl = &http.Server{Handler: handler, ReadHeaderTimeout: 5 * time.Second}
	n.ctlLn = ln
	go func() { _ = n.ctl.Serve(ln) }()
	return nil
}

// --- dialling out (a copy reaching its home, ruling 51g g2) ----------------------------------------------------------

var errRefused = errors.New("not a device of this node's user")

// dialTarget resolves host (a tailnet address or a MagicDNS name this node knows as a peer) to an address and admits
// it only if it is an untagged device of the user who signed this node in, not one shared in from another tailnet:
// the same rule admit applies to who may come in. Anything else (a public address, the LAN, another user's device)
// is refused before a packet leaves.
func (n *node) dialTarget(ctx context.Context, hostport string) (string, error) {
	host, port, err := net.SplitHostPort(hostport)
	if err != nil {
		return "", errRefused
	}
	if p, err := strconv.Atoi(port); err != nil || p < 1 || p > 65535 {
		return "", errRefused
	}
	st, err := n.lc.Status(ctx)
	if err != nil || st.BackendState != "Running" || st.Self == nil || st.Self.UserID.IsZero() {
		return "", errNotRunning
	}
	ip, err := netip.ParseAddr(host)
	if err != nil {
		name := strings.TrimSuffix(strings.ToLower(host), ".")
		for _, peer := range st.Peer {
			if strings.TrimSuffix(strings.ToLower(peer.DNSName), ".") == name && len(peer.TailscaleIPs) > 0 {
				ip = peer.TailscaleIPs[0]
				break
			}
		}
		if !ip.IsValid() {
			return "", errRefused
		}
	}
	target := net.JoinHostPort(ip.Unmap().String(), port)
	who, err := n.lc.WhoIs(ctx, target)
	if err != nil || who == nil || who.Node == nil || who.Node.IsTagged() || !who.Node.Sharer.IsZero() {
		return "", errRefused
	}
	if who.Node.User != st.Self.UserID {
		return "", errRefused
	}
	return target, nil
}

var errNotRunning = errors.New("the node is not signed in")

func (n *node) serveDial(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 8*time.Second)
	defer cancel()
	target, err := n.dialTarget(ctx, r.Host)
	switch {
	case errors.Is(err, errNotRunning):
		http.Error(w, err.Error(), http.StatusServiceUnavailable)
		return
	case err != nil:
		http.Error(w, err.Error(), http.StatusForbidden)
		return
	}
	up, err := n.srv.Dial(ctx, "tcp", target)
	if err != nil {
		http.Error(w, "no answer", http.StatusBadGateway)
		return
	}
	hj, ok := w.(http.Hijacker)
	if !ok {
		_ = up.Close()
		http.Error(w, "no stream", http.StatusInternalServerError)
		return
	}
	conn, buf, err := hj.Hijack()
	if err != nil {
		_ = up.Close()
		return
	}
	defer conn.Close()
	defer up.Close()
	_ = conn.SetDeadline(time.Time{}) // the control server's header deadline does not bound a stream
	if _, err := conn.Write([]byte("HTTP/1.1 200 OK\r\n\r\n")); err != nil {
		return
	}
	var from io.Reader = conn
	if buf != nil && buf.Reader.Buffered() > 0 {
		from = io.MultiReader(buf.Reader, conn) // bytes the caller sent before our answer
	}
	done := make(chan struct{}, 2)
	go func() { _, _ = io.Copy(up, from); closeWrite(up); done <- struct{}{} }()
	go func() { _, _ = io.Copy(conn, up); closeWrite(conn); done <- struct{}{} }()
	<-done
	<-done
}

func writeJSON(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(v)
}

// scratchTLSListener serves HTTPS with a certificate made here for the node's own name: a scratch tailnet's control
// server issues none. Allowed only when the control server is on this computer (config.check).
func (n *node) scratchTLSListener(addr string) (net.Listener, error) {
	st, err := n.lc.StatusWithoutPeers(context.Background())
	if err != nil || st.Self == nil {
		return nil, errors.New("no node name yet")
	}
	name := strings.TrimSuffix(st.Self.DNSName, ".")
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return nil, err
	}
	tmpl := &x509.Certificate{
		SerialNumber: big.NewInt(time.Now().UnixNano()),
		Subject:      pkix.Name{CommonName: name},
		DNSNames:     []string{name},
		NotBefore:    time.Now().Add(-time.Minute),
		NotAfter:     time.Now().Add(24 * time.Hour),
		KeyUsage:     x509.KeyUsageDigitalSignature,
		ExtKeyUsage:  []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
	}
	der, err := x509.CreateCertificate(rand.Reader, tmpl, tmpl, &key.PublicKey, key)
	if err != nil {
		return nil, err
	}
	ln, err := n.srv.Listen("tcp", addr)
	if err != nil {
		return nil, err
	}
	cert := tls.Certificate{Certificate: [][]byte{der}, PrivateKey: key}
	return tls.NewListener(ln, &tls.Config{Certificates: []tls.Certificate{cert}}), nil
}
