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
	n := newNode(c, log.Printf) // stderr: the backend keeps it in tailnet/node.log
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
	doorUp     bool // the door's forward is open (it needs no certificate)
	apiUp      bool // the API's listener is open
	haveCert   bool // a certificate for this node's name was issued: only then is one offered to a caller
	served     bool // a real handshake on this node's own address succeeded: only then is the address given out
	listeners  []net.Listener
	httpsError string             // why there is no address: the tailnet's HTTPS is off (apiUp false), or the certificate failed
	stopCheck  context.CancelFunc // ends the certificate check under way (a sign-out)
	getCert    func(ctx context.Context, name string) (*tls.Certificate, error)
	roots      *x509.CertPool // nil: the system's (a scratch tailnet trusts its own)
	ctl        *http.Server
	ctlLn      net.Listener
	closed     bool
	logf       func(string, ...any)
}

func newNode(c config, logf func(string, ...any)) *node {
	if logf == nil {
		logf = func(string, ...any) {}
	}
	n := &node{c: c, logf: logf}
	n.getCert = n.tailscaleCert
	if c.scratchTLS {
		get, roots, err := scratchCert()
		if err != nil {
			get = func(context.Context, string) (*tls.Certificate, error) { return nil, err }
		}
		n.getCert, n.roots = get, roots
	}
	return n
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
		Logf:       certLines(n.logf),       // the node's own chatter is dropped, all but what it says of its certificate
		UserLogf:   func(string, ...any) {}, // its sign-in link is the control socket's to give, never a log's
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

// certLines keeps the lines Tailscale logs about this node's certificate (`cert("<name>"): ...`) and drops the rest.
func certLines(logf func(string, ...any)) func(string, ...any) {
	return func(format string, args ...any) {
		if strings.HasPrefix(format, `cert("`) {
			logf(format, args...)
		}
	}
}

// listenWhenRunning opens the two forwards once the node is signed in, then keeps the HTTPS address honest. The HTTPS
// listener needs MagicDNS and HTTPS turned on for the tailnet; until the person turns them on, it says why and tries
// again every 15 s. The door's forward needs neither, so it never waits for them.
func (n *node) listenWhenRunning() {
	for !n.isClosed() {
		st, err := n.lc.StatusWithoutPeers(context.Background())
		if err != nil || st.BackendState != "Running" {
			time.Sleep(time.Second)
			continue
		}
		err = n.openListeners()
		n.setHTTPSError(err)
		if err == nil {
			n.keepCertificate() // until a sign-out closes the listeners: then wait for the next sign-in
			continue
		}
		time.Sleep(15 * time.Second)
	}
}

func (n *node) isClosed() bool {
	n.mu.Lock()
	defer n.mu.Unlock()
	return n.closed
}

func (n *node) setHTTPSError(err error) {
	n.mu.Lock()
	defer n.mu.Unlock()
	n.httpsError = ""
	if err != nil {
		n.httpsError = err.Error()
	}
}

func (n *node) openListeners() error {
	n.mu.Lock()
	doorUp := n.doorUp
	n.mu.Unlock()
	if n.c.doorTarget != "" && !doorUp {
		door, err := n.srv.Listen("tcp", fmt.Sprintf(":%d", n.c.doorPort))
		if err != nil {
			return err
		}
		n.mu.Lock()
		n.listeners, n.doorUp = append(n.listeners, door), true
		n.mu.Unlock()
		go n.forward(door, n.c.doorTarget)
	}
	if !n.c.plainAPI && !n.c.scratchTLS {
		if err := n.httpsAllowed(); err != nil {
			return err
		}
	}
	api, err := n.srv.Listen("tcp", fmt.Sprintf(":%d", n.c.apiPort))
	if err != nil {
		return err
	}
	if !n.c.plainAPI {
		api = tls.NewListener(api, &tls.Config{GetCertificate: n.offerCert})
	}
	n.mu.Lock()
	n.listeners, n.apiUp = append(n.listeners, api), true
	n.mu.Unlock()
	go n.forward(api, n.c.apiTarget)
	return nil
}

// httpsAllowed: the tailnet's two switches a certificate needs, both the person's (what tsnet's ListenTLS checks).
func (n *node) httpsAllowed() error {
	st, err := n.lc.StatusWithoutPeers(context.Background())
	if err != nil {
		return err
	}
	if st.CurrentTailnet == nil || !st.CurrentTailnet.MagicDNSEnabled {
		return errors.New("MagicDNS is off for this tailnet")
	}
	if len(st.CertDomains) == 0 {
		return errors.New("HTTPS certificates are off for this tailnet")
	}
	return nil
}

// --- the certificate --------------------------------------------------------------------------------------------------

// certRetry is how long the node waits after each failed try. Let's Encrypt refuses a name after five failed checks in
// an hour, so it starts quick and settles at four tries in any later hour.
var certRetry = []time.Duration{20 * time.Second, time.Minute, 4 * time.Minute, 15 * time.Minute}

// certRecheck is how often a working address is checked again (and an ageing certificate renewed).
var certRecheck = time.Hour

const certTimeout = 2 * time.Minute

// keepCertificate asks for the certificate as soon as the node listens, instead of leaving it to the first caller's
// handshake (2026-12-11: the node said its address was ready for five days with no certificate; the first phone to try
// it met a TLS error). The address counts as available only once a handshake on it succeeds. It returns when the
// listeners close.
func (n *node) keepCertificate() {
	failed, said := 0, false
	for {
		name, err := n.checkAddress()
		if err == errClosed {
			return
		}
		n.setHTTPSError(err)
		wait := certRecheck
		if err != nil {
			wait = certRetry[min(failed, len(certRetry)-1)]
			failed, said = failed+1, false
			n.logf("https://%s does not answer yet, next try in %s: %v", name, wait, err)
		} else {
			if !said {
				n.logf("https://%s answers", name)
			}
			failed, said = 0, true
		}
		for end := time.Now().Add(wait); time.Now().Before(end); time.Sleep(200 * time.Millisecond) {
			if n.apiClosed() {
				return
			}
		}
	}
}

var errClosed = errors.New("closed")

func (n *node) apiClosed() bool {
	n.mu.Lock()
	defer n.mu.Unlock()
	return n.closed || !n.apiUp
}

// checkAddress gets (or renews) the certificate and makes a handshake on the node's own address, as a phone would.
func (n *node) checkAddress() (string, error) {
	ctx, cancel := context.WithTimeout(context.Background(), certTimeout)
	defer cancel()
	n.mark(func() { n.stopCheck = cancel })
	st, err := n.lc.StatusWithoutPeers(ctx)
	if err != nil || st.Self == nil || len(st.Self.TailscaleIPs) == 0 || st.Self.DNSName == "" {
		return "", errors.New("the node has no name yet")
	}
	name := strings.TrimSuffix(st.Self.DNSName, ".")
	if !n.c.plainAPI {
		_, err = n.getCert(ctx, name)
		n.mark(func() { n.haveCert = err == nil })
		if err == nil {
			err = n.handshake(ctx, name, net.JoinHostPort(st.Self.TailscaleIPs[0].String(), strconv.Itoa(n.c.apiPort)))
		}
	}
	if n.apiClosed() {
		return name, errClosed
	}
	n.mark(func() { n.served = err == nil })
	return name, err
}

func (n *node) mark(f func()) {
	n.mu.Lock()
	defer n.mu.Unlock()
	f()
}

func (n *node) handshake(ctx context.Context, name, addr string) error {
	ctx, cancel := context.WithTimeout(ctx, 15*time.Second)
	defer cancel()
	raw, err := n.srv.Dial(ctx, "tcp", addr)
	if err != nil {
		return fmt.Errorf("dialling this node's own address: %w", err)
	}
	defer raw.Close()
	if err := tls.Client(raw, &tls.Config{ServerName: name, RootCAs: n.roots}).HandshakeContext(ctx); err != nil {
		return fmt.Errorf("TLS handshake: %w", err)
	}
	return nil
}

// offerCert answers a caller's handshake. Without a certificate it refuses at once: only keepCertificate asks for one,
// so callers trying again never spend Let's Encrypt's few tries.
func (n *node) offerCert(hi *tls.ClientHelloInfo) (*tls.Certificate, error) {
	n.mu.Lock()
	have := n.haveCert
	n.mu.Unlock()
	if !have {
		return nil, errors.New("no certificate yet")
	}
	if hi.ServerName == "" {
		return nil, errors.New("no server name")
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	return n.getCert(ctx, hi.ServerName)
}

// tailscaleCert is the node's certificate from Tailscale: the kept one, renewed in the background as it ages, or a new
// one from Let's Encrypt (which can take half a minute).
func (n *node) tailscaleCert(ctx context.Context, name string) (*tls.Certificate, error) {
	certPEM, keyPEM, err := n.lc.CertPair(ctx, name)
	if err != nil {
		return nil, err
	}
	cert, err := tls.X509KeyPair(certPEM, keyPEM)
	if err != nil {
		return nil, err
	}
	return &cert, nil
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
	URL        string `json:"url,omitempty"`        // https://<dnsName> once a handshake there succeeded
	HTTPS      string `json:"https"`                // off: MagicDNS or HTTPS is off for the tailnet | pending | available
	HTTPSError string `json:"httpsError,omitempty"` // why it is off, or why the certificate failed while pending
	Login      string `json:"login,omitempty"`      // display only, for the person's own screen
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
	apiUp, served, doorUp, herr := n.apiUp, n.served, n.doorUp, n.httpsError
	n.mu.Unlock()
	if doorUp {
		out.DoorPort = n.c.doorPort
	}
	out.HTTPSError = herr
	switch {
	case served && out.DNSName != "":
		out.HTTPS = "available"
		if n.c.plainAPI {
			out.URL = fmt.Sprintf("http://%s:%d", out.DNSName, n.c.apiPort)
		} else {
			out.URL = "https://" + out.DNSName
		}
	case herr != "" && !apiUp:
		out.HTTPS = "off"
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
		n.listeners, n.doorUp, n.apiUp, n.haveCert, n.served, n.httpsError = nil, false, false, false, false, ""
		if n.stopCheck != nil {
			n.stopCheck()
		}
		n.mu.Unlock()
		for _, ln := range lns {
			_ = ln.Close()
		}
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

// scratchCert is a certificate made here for the node's own name, and the roots that trust it: a scratch tailnet's
// control server issues none. Allowed only when the control server is on this computer (config.check).
func scratchCert() (func(context.Context, string) (*tls.Certificate, error), *x509.CertPool, error) {
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		return nil, nil, err
	}
	ca := &x509.Certificate{
		SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: "scratch tailnet"}, IsCA: true,
		BasicConstraintsValid: true, KeyUsage: x509.KeyUsageCertSign,
		NotBefore: time.Now().Add(-time.Minute), NotAfter: time.Now().Add(24 * time.Hour),
	}
	caDER, err := x509.CreateCertificate(rand.Reader, ca, ca, &key.PublicKey, key)
	if err != nil {
		return nil, nil, err
	}
	caCert, err := x509.ParseCertificate(caDER)
	if err != nil {
		return nil, nil, err
	}
	roots := x509.NewCertPool()
	roots.AddCert(caCert)
	return func(_ context.Context, name string) (*tls.Certificate, error) {
		der, err := x509.CreateCertificate(rand.Reader, &x509.Certificate{
			SerialNumber: big.NewInt(time.Now().UnixNano()), Subject: pkix.Name{CommonName: name}, DNSNames: []string{name},
			NotBefore: ca.NotBefore, NotAfter: ca.NotAfter, KeyUsage: x509.KeyUsageDigitalSignature,
			ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
		}, caCert, &key.PublicKey, key)
		if err != nil {
			return nil, err
		}
		return &tls.Certificate{Certificate: [][]byte{der, caDER}, PrivateKey: key}, nil
	}, roots, nil
}
