package main

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"tailscale.com/envknob"
	"tailscale.com/feature/buildfeatures"
	"tailscale.com/ipn/store/mem"
	"tailscale.com/net/netns"
	"tailscale.com/tailcfg"
	"tailscale.com/tsnet"
	"tailscale.com/tstest/integration"
	"tailscale.com/tstest/integration/testcontrol"
	"tailscale.com/types/logger"
)

// A scratch tailnet: Tailscale's in-memory control server and a DERP on loopback. Never a real account.
func scratchTailnet(t *testing.T, sameUser bool) string {
	url, _ := scratchControl(t, sameUser, false)
	return url
}

func scratchControl(t *testing.T, sameUser, requireAuth bool) (string, *testcontrol.Server) {
	netns.SetEnabled(false)
	t.Cleanup(func() { netns.SetEnabled(true) })
	derpMap := integration.RunDERPAndSTUN(t, logger.Discard, "127.0.0.1")
	control := &testcontrol.Server{
		DERPMap:          derpMap,
		DNSConfig:        &tailcfg.DNSConfig{Proxied: true},
		MagicDNSDomain:   "tail-scale.ts.net",
		AllNodesSameUser: sameUser,
		RequireAuth:      requireAuth,
		Logf:             logger.Discard,
	}
	control.HTTPTestServer = httptest.NewUnstartedServer(control)
	control.HTTPTestServer.Start()
	t.Cleanup(control.HTTPTestServer.Close)
	return control.HTTPTestServer.URL, control
}

// shortDir keeps unix socket paths under the 104-byte limit macOS sets.
func shortDir(t *testing.T) string {
	d, err := os.MkdirTemp("/tmp", "cct")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { os.RemoveAll(d) })
	return d
}

type rig struct {
	home      *node
	backend   *httptest.Server
	door      net.Listener
	doorPort  int
	client    *tsnet.Server
	controlCl *http.Client
	control   string
}

func startRig(t *testing.T, sameUser bool) *rig {
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	t.Cleanup(cancel)
	controlURL := scratchTailnet(t, sameUser)

	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		io.WriteString(w, "backend:"+r.URL.Path)
	}))
	t.Cleanup(backend.Close)
	door, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { door.Close() })
	go func() {
		for {
			c, err := door.Accept()
			if err != nil {
				return
			}
			go func() { defer c.Close(); io.Copy(c, c) }() // an echo stands in for the sealed door
		}
	}()
	doorPort := door.Addr().(*net.TCPAddr).Port

	dir := shortDir(t)
	c := config{
		dir: filepath.Join(dir, "n"), hostname: "cicada-home", controlURL: controlURL,
		socket: filepath.Join(dir, "s"), apiTarget: strings.TrimPrefix(backend.URL, "http://"),
		doorPort: doorPort, doorTarget: fmt.Sprintf("127.0.0.1:%d", doorPort),
		apiPort: 80, plainAPI: true,
	}
	if err := c.check(); err != nil {
		t.Fatal(err)
	}
	home := newNode(c, nil)
	if err := home.start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(home.close)

	client := &tsnet.Server{
		Dir: filepath.Join(dir, "c"), ControlURL: controlURL, Hostname: "cicada-phone",
		Store: new(mem.Store), Ephemeral: true, Logf: logger.Discard,
	}
	t.Cleanup(func() { client.Close() })
	if _, err := client.Up(ctx); err != nil {
		t.Fatal(err)
	}
	controlCl := &http.Client{Transport: &http.Transport{
		DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			return (&net.Dialer{}).DialContext(ctx, "unix", c.socket)
		},
	}}
	r := &rig{home: home, backend: backend, door: door, doorPort: doorPort, client: client, controlCl: controlCl,
		control: controlURL}
	r.waitRunning(t, ctx)
	return r
}

func (r *rig) status(t *testing.T) status {
	resp, err := r.controlCl.Get("http://x/status")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	var st status
	if err := json.NewDecoder(resp.Body).Decode(&st); err != nil {
		t.Fatal(err)
	}
	return st
}

func (r *rig) waitRunning(t *testing.T, ctx context.Context) status {
	for {
		st := r.status(t)
		if st.State == "running" && st.HTTPS == "available" {
			return st
		}
		select {
		case <-ctx.Done():
			t.Fatalf("node never served: %+v", st)
		case <-time.After(200 * time.Millisecond):
		}
	}
}

func (r *rig) homeIP(t *testing.T) string {
	ip4, _ := r.home.srv.TailscaleIPs()
	if !ip4.IsValid() {
		t.Fatal("home has no tailnet address")
	}
	return ip4.String()
}

func TestSameUserReachesAPIAndDoor(t *testing.T) {
	r := startRig(t, true)
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	st := r.status(t)
	if !strings.HasPrefix(st.DNSName, "cicada-home.") || st.URL == "" || st.DoorPort != r.doorPort {
		t.Fatalf("status: %+v", st)
	}
	if st.Login == "" {
		t.Fatalf("status names no login: %+v", st)
	}

	hc := r.client.HTTPClient()
	resp, err := hc.Get("http://" + r.homeIP(t) + ":80/healthz")
	if err != nil {
		t.Fatal(err)
	}
	body, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if string(body) != "backend:/healthz" {
		t.Fatalf("API forward: %q", body)
	}

	conn, err := r.client.Dial(ctx, "tcp", fmt.Sprintf("%s:%d", r.homeIP(t), r.doorPort))
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	conn.SetDeadline(time.Now().Add(10 * time.Second))
	if _, err := conn.Write([]byte("hello")); err != nil {
		t.Fatal(err)
	}
	buf := make([]byte, 5)
	if _, err := io.ReadFull(conn, buf); err != nil || string(buf) != "hello" {
		t.Fatalf("door forward: %q %v", buf, err)
	}
}

func TestAnotherUserIsClosedBeforeTheBackend(t *testing.T) {
	r := startRig(t, false)
	// The other user's device does reach the node (a listener with no admission answers it), so the refusal below
	// is the admission's, not an unreachable peer's.
	open, err := r.home.srv.Listen("tcp", ":81")
	if err != nil {
		t.Fatal(err)
	}
	defer open.Close()
	go func() {
		if c, err := open.Accept(); err == nil {
			c.Write([]byte("k"))
			c.Close()
		}
	}()
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	probe, err := r.client.Dial(ctx, "tcp", r.homeIP(t)+":81")
	if err != nil {
		t.Fatalf("the other user's device cannot reach the node at all: %v", err)
	}
	one := make([]byte, 1)
	probe.SetDeadline(time.Now().Add(10 * time.Second))
	if _, err := io.ReadFull(probe, one); err != nil {
		t.Fatalf("no answer from the open listener: %v", err)
	}
	probe.Close()
	hc := r.client.HTTPClient()
	hc.Timeout = 10 * time.Second
	resp, err := hc.Get("http://" + r.homeIP(t) + ":80/healthz")
	if err == nil {
		body, _ := io.ReadAll(resp.Body)
		resp.Body.Close()
		t.Fatalf("a device of another user got an answer: %q", body)
	}
}

// The node is built with tailnet/build-tags; run the tests with them too (make test-tailnet, CI).
func TestBuiltWithoutLogUploadPeerAPIOrPortMapping(t *testing.T) {
	if buildfeatures.HasLogTail || buildfeatures.HasPeerAPIServer || buildfeatures.HasPortMapper {
		t.Fatalf("built without tailnet/build-tags: log upload %v, peer API %v, port mapping %v",
			buildfeatures.HasLogTail, buildfeatures.HasPeerAPIServer, buildfeatures.HasPortMapper)
	}
}

func TestQuietTurnsOffLogUploadAndPortMapping(t *testing.T) {
	quiet()
	if !envknob.NoLogsNoSupport() {
		t.Error("log upload still on")
	}
	if !envknob.Bool("TS_DISABLE_PORTMAPPER") {
		t.Error("router port mapping still on")
	}
}

func TestConfigRefusesNonLoopbackTargets(t *testing.T) {
	for _, api := range []string{"0.0.0.0:8000", "192.168.1.2:8000", "example.com:80", "nonsense"} {
		c := config{dir: "d", socket: "s", apiTarget: api}
		if c.check() == nil {
			t.Errorf("%s accepted", api)
		}
	}
	c := config{dir: "d", socket: "s", apiTarget: "127.0.0.1:8000", doorTarget: "10.0.0.1:9"}
	if c.check() == nil {
		t.Error("a non-loopback door accepted")
	}
	for _, control := range []string{"", "https://controlplane.tailscale.com", "https://headscale.example.com"} {
		c := config{dir: "d", socket: "s", apiTarget: "127.0.0.1:8000", scratchTLS: true, controlURL: control}
		if c.check() == nil {
			t.Errorf("a self-signed certificate allowed with control %q", control)
		}
	}
	c = config{dir: "d", socket: "s", apiTarget: "127.0.0.1:8000", scratchTLS: true, controlURL: "http://127.0.0.1:5555"}
	if err := c.check(); err != nil {
		t.Errorf("a scratch tailnet on loopback refused: %v", err)
	}
}

func TestSignInGivesALinkThenServes(t *testing.T) {
	controlURL, control := scratchControl(t, true, true)
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {}))
	defer backend.Close()
	dir := shortDir(t)
	c := config{dir: filepath.Join(dir, "n"), hostname: "cicada-home", controlURL: controlURL,
		socket: filepath.Join(dir, "s"), apiTarget: strings.TrimPrefix(backend.URL, "http://"), apiPort: 80, plainAPI: true}
	home := newNode(c, nil)
	if err := home.start(); err != nil {
		t.Fatal(err)
	}
	defer home.close()
	cl := &http.Client{Transport: &http.Transport{DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
		return (&net.Dialer{}).DialContext(ctx, "unix", c.socket)
	}}}
	resp, err := cl.Post("http://x/login", "application/json", nil)
	if err != nil {
		t.Fatal(err)
	}
	var st status
	json.NewDecoder(resp.Body).Decode(&st)
	resp.Body.Close()
	if st.State != "needs_login" || !strings.Contains(st.AuthURL, "/auth/") {
		t.Fatalf("before sign-in: %+v", st)
	}
	if !control.CompleteAuth(st.AuthURL) {
		t.Fatal("the scratch control did not know the link")
	}
	r := &rig{home: home, controlCl: cl}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	if got := r.waitRunning(t, ctx); got.AuthURL != "" {
		t.Fatalf("a signed-in node still shows a link: %+v", got)
	}
	info, err := os.Stat(c.socket)
	if err != nil || info.Mode().Perm() != 0o600 {
		t.Fatalf("control socket mode: %v %v", info.Mode().Perm(), err)
	}
}

// startCopy runs a second node, as a copy's backend would (ruling 51g g2): the same program, its own state and socket.
func (r *rig) startCopy(t *testing.T, ctx context.Context) (*node, string) {
	dir := shortDir(t)
	c := config{
		dir: filepath.Join(dir, "n"), hostname: "cicada-copy", controlURL: r.control,
		socket: filepath.Join(dir, "s"), apiTarget: strings.TrimPrefix(r.backend.URL, "http://"),
		apiPort: 80, plainAPI: true,
	}
	cp := newNode(c, nil)
	if err := cp.start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(cp.close)
	for {
		if st := cp.status(ctx); st.State == "running" && st.HTTPS == "available" {
			break
		}
		select {
		case <-ctx.Done():
			t.Fatal("the copy's node never ran")
		case <-time.After(200 * time.Millisecond):
		}
	}
	return cp, c.socket
}

// dialThrough opens a CONNECT stream on a node's control socket, the way tailnet_node.dial does. It returns the
// answer's status line and, on 200, the stream.
func dialThrough(t *testing.T, socket, target string) (string, net.Conn) {
	conn, err := net.DialTimeout("unix", socket, 5*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	conn.SetDeadline(time.Now().Add(20 * time.Second))
	fmt.Fprintf(conn, "CONNECT %s HTTP/1.1\r\nHost: %s\r\n\r\n", target, target)
	head := make([]byte, 0, 256)
	one := make([]byte, 1)
	for !strings.HasSuffix(string(head), "\r\n\r\n") && len(head) < 4096 {
		if _, err := conn.Read(one); err != nil {
			break
		}
		head = append(head, one[0])
	}
	line, _, _ := strings.Cut(string(head), "\r\n")
	if !strings.Contains(line, " 200 ") {
		conn.Close()
		return line, nil
	}
	return line, conn
}

func (r *rig) homeName(t *testing.T) string {
	st := r.status(t)
	if st.DNSName == "" {
		t.Fatal("home has no name")
	}
	return st.DNSName
}

func TestACopyReachesItsHomesDoorThroughItsNode(t *testing.T) {
	r := startRig(t, true)
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	_, sock := r.startCopy(t, ctx)
	for _, host := range []string{r.homeName(t), r.homeIP(t)} {
		target := fmt.Sprintf("%s:%d", host, r.doorPort)
		var conn net.Conn
		var line string
		for conn == nil { // the copy may learn of the home a moment after it runs
			line, conn = dialThrough(t, sock, target)
			if conn == nil {
				select {
				case <-ctx.Done():
					t.Fatalf("CONNECT %s: %s", target, line)
				case <-time.After(300 * time.Millisecond):
				}
			}
		}
		if _, err := conn.Write([]byte("hello")); err != nil {
			t.Fatal(err)
		}
		buf := make([]byte, 5)
		if _, err := io.ReadFull(conn, buf); err != nil || string(buf) != "hello" {
			t.Fatalf("door through the copy's node (%s): %q %v", host, buf, err)
		}
		conn.Close()
	}
}

func TestACopyDialsNothingButItsOwnUsersDevices(t *testing.T) {
	r := startRig(t, true)
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	_, sock := r.startCopy(t, ctx)
	for _, target := range []string{
		fmt.Sprintf("127.0.0.1:%d", r.doorPort), // this computer: never through the node
		"192.168.1.10:80",                         // the LAN
		"1.1.1.1:443",                             // the internet
		"cicada-nowhere.tail-scale.ts.net:80",     // a name no peer has
		"100.100.100.100:53",                      // Tailscale's own service address
		r.homeIP(t) + ":0",
		r.homeIP(t),
	} {
		if line, conn := dialThrough(t, sock, target); conn != nil || !strings.Contains(line, " 403 ") {
			if conn != nil {
				conn.Close()
			}
			t.Fatalf("CONNECT %s answered %q, want 403", target, line)
		}
	}
}

func TestAnotherUsersCopyCannotReachTheDoor(t *testing.T) {
	r := startRig(t, false) // every node its own user
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	_, sock := r.startCopy(t, ctx)
	target := fmt.Sprintf("%s:%d", r.homeIP(t), r.doorPort)
	// Refused at the copy (the home is not its user's device) ...
	deadline := time.Now().Add(15 * time.Second)
	for {
		line, conn := dialThrough(t, sock, target)
		if conn != nil {
			conn.Close()
			t.Fatalf("another user's copy opened a stream to the door: %s", line)
		}
		if strings.Contains(line, " 403 ") || time.Now().After(deadline) {
			if !strings.Contains(line, " 403 ") {
				t.Fatalf("CONNECT %s: %q, want 403", target, line)
			}
			break
		}
		time.Sleep(300 * time.Millisecond)
	}
	// ... and closed at the home, had it dialled anyway (the client below is that other user's device).
	conn, err := r.client.Dial(ctx, "tcp", target)
	if err == nil {
		conn.SetDeadline(time.Now().Add(10 * time.Second))
		conn.Write([]byte("hello"))
		buf := make([]byte, 5)
		if n, _ := io.ReadFull(conn, buf); n > 0 {
			t.Fatalf("the door answered another user's device: %q", buf[:n])
		}
		conn.Close()
	}
}

// tlsHome is a signed-in node that serves HTTPS on the scratch tailnet, its certificate given by wrap (around the
// scratch one), and a phone of the same user.
func tlsHome(t *testing.T, wrap func(real func(context.Context, string) (*tls.Certificate, error)) func(context.Context,
	string) (*tls.Certificate, error)) (*rig, func() string) {
	controlURL := scratchTailnet(t, true)
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		io.WriteString(w, "backend:"+r.URL.Path)
	}))
	t.Cleanup(backend.Close)
	door, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { door.Close() })
	doorPort := door.Addr().(*net.TCPAddr).Port
	dir := shortDir(t)
	c := config{dir: filepath.Join(dir, "n"), hostname: "cicada-home", controlURL: controlURL, scratchTLS: true,
		socket: filepath.Join(dir, "s"), apiTarget: strings.TrimPrefix(backend.URL, "http://"), apiPort: 443,
		doorPort: doorPort, doorTarget: fmt.Sprintf("127.0.0.1:%d", doorPort)}
	if err := c.check(); err != nil {
		t.Fatal(err)
	}
	var mu sync.Mutex
	var log strings.Builder
	home := newNode(c, func(format string, args ...any) {
		mu.Lock()
		defer mu.Unlock()
		fmt.Fprintf(&log, format+"\n", args...)
	})
	home.getCert = wrap(home.getCert)
	if err := home.start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(home.close)
	client := &tsnet.Server{Dir: filepath.Join(dir, "c"), ControlURL: controlURL, Hostname: "cicada-phone",
		Store: new(mem.Store), Ephemeral: true, Logf: logger.Discard}
	t.Cleanup(func() { client.Close() })
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	t.Cleanup(cancel)
	if _, err := client.Up(ctx); err != nil {
		t.Fatal(err)
	}
	r := &rig{home: home, client: client, doorPort: doorPort, controlCl: &http.Client{Transport: &http.Transport{
		DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			return (&net.Dialer{}).DialContext(ctx, "unix", c.socket)
		}}}}
	return r, func() string { mu.Lock(); defer mu.Unlock(); return log.String() }
}

// 2026-12-11: every handshake died with `internal error` while the status said `available`, because listening counted.
// A certificate that fails is said as it is (with the reason, in the log too), no address is given out, the door is
// served all the same, callers trying again ask for nothing, and the address appears once a handshake works.
func TestTheAddressIsGivenOnlyOnceAHandshakeSucceeds(t *testing.T) {
	defer func(was []time.Duration) { certRetry = was }(certRetry)
	certRetry = []time.Duration{300 * time.Millisecond}
	var mu sync.Mutex
	fails, asked := true, 0
	r, log := tlsHome(t, func(real func(context.Context, string) (*tls.Certificate, error)) func(context.Context,
		string) (*tls.Certificate, error) {
		return func(ctx context.Context, name string) (*tls.Certificate, error) {
			mu.Lock()
			defer mu.Unlock()
			asked++
			if fails {
				return nil, errors.New("acme: no TXT record found")
			}
			return real(ctx, name)
		}
	})
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	var st status
	for st = r.status(t); st.HTTPSError == ""; st = r.status(t) {
		if ctx.Err() != nil {
			t.Fatalf("the error never showed: %+v", st)
		}
		time.Sleep(50 * time.Millisecond)
	}
	if st.HTTPS != "pending" || st.URL != "" || !strings.Contains(st.HTTPSError, "no TXT record") {
		t.Fatalf("a failing certificate: %+v", st)
	}
	if st.DoorPort != r.doorPort {
		t.Fatalf("the door waits for a certificate it does not need: %+v", st)
	}
	if !strings.Contains(log(), "no TXT record") {
		t.Fatalf("the log does not say why: %q", log())
	}
	phone := func() error {
		raw, err := r.client.Dial(ctx, "tcp", r.homeIP(t)+":443")
		if err != nil {
			t.Fatal(err)
		}
		defer raw.Close()
		return tls.Client(raw, &tls.Config{ServerName: st.DNSName, RootCAs: r.home.roots}).HandshakeContext(ctx)
	}
	asks := func() int { mu.Lock(); defer mu.Unlock(); return asked }
	before := asks()
	started := time.Now()
	for range 5 {
		if phone() == nil {
			t.Fatal("a handshake without a certificate succeeded")
		}
	}
	if made := asks() - before; made > int(time.Since(started)/certRetry[0])+1 {
		t.Fatalf("callers asked for certificates themselves: %d", made)
	}

	mu.Lock()
	fails = false
	mu.Unlock()
	st = r.waitRunning(t, ctx)
	if st.HTTPSError != "" || st.URL != "https://"+st.DNSName {
		t.Fatalf("a served address: %+v", st)
	}
	if err := phone(); err != nil {
		t.Fatalf("available, yet a phone's handshake fails: %v", err)
	}
}

func TestOnlyTheCertificatesLinesAreKept(t *testing.T) {
	var got []string
	logf := certLines(func(format string, args ...any) { got = append(got, fmt.Sprintf(format, args...)) })
	logf("magicsock: %s", "chatter")
	logf(`cert("a.example.ts.net"): getCertPEM: %v`, "refused")
	if len(got) != 1 || !strings.Contains(got[0], "refused") {
		t.Fatalf("kept: %q", got)
	}
}

func TestSigningOutTakesTheAddressAway(t *testing.T) {
	r, _ := tlsHome(t, func(real func(context.Context, string) (*tls.Certificate, error)) func(context.Context,
		string) (*tls.Certificate, error) {
		return real
	})
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	r.waitRunning(t, ctx)
	resp, err := r.controlCl.Post("http://x/logout", "application/json", nil)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if st := r.status(t); st.HTTPS != "pending" || st.URL != "" || st.DoorPort != 0 {
		t.Fatalf("signed out: %+v", st)
	}
}
