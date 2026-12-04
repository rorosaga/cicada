// Command scratch-control is a scratch tailnet for testing Cicada's node: Tailscale's in-memory control server and a
// DERP relay on loopback, never a real account. It prints its control URL, then serves, beside the control protocol:
//
//	POST /scratch/approve?url=<sign-in link>  completes that sign-in, as the person would on Tailscale's page
//
// Development only: `make` never builds it into a release. Run: go run ./cmd/scratch-control
package main

import (
	"flag"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/signal"
	"strings"
	"testing"

	"tailscale.com/envknob"
	"tailscale.com/logtail"
	"tailscale.com/net/netns"
	"tailscale.com/tailcfg"
	"tailscale.com/tstest/integration"
	"tailscale.com/tstest/integration/testcontrol"
	"tailscale.com/types/logger"
)

type tb struct{ cleanups []func() }

// testingTB lends the scratch helpers the few testing.TB methods they call; any other call is a bug and panics.
type testingTB struct {
	testing.TB
	t *tb
}

func (w testingTB) Cleanup(f func())    { w.t.cleanups = append(w.t.cleanups, f) }
func (w testingTB) Helper()             {}
func (w testingTB) Logf(string, ...any) {}
func (w testingTB) Log(...any)          {}
func (w testingTB) Name() string        { return "scratch-control" }
func (w testingTB) Fatal(args ...any)   { fmt.Fprintln(os.Stderr, args...); os.Exit(1) }
func (w testingTB) Fatalf(format string, args ...any) {
	fmt.Fprintf(os.Stderr, format+"\n", args...)
	os.Exit(1)
}
func (w testingTB) Errorf(format string, args ...any) { fmt.Fprintf(os.Stderr, format+"\n", args...) }

func main() {
	requireAuth := flag.Bool("require-auth", true, "a new node needs a sign-in link approved")
	flag.Parse()
	// A scratch tailnet never reaches Tailscale: no log upload, no router port mapping (as the node itself).
	envknob.SetNoLogsNoSupport()
	envknob.Setenv("TS_DISABLE_PORTMAPPER", "true")
	logtail.Disable()
	netns.SetEnabled(false)
	t := &tb{}
	derpMap := integration.RunDERPAndSTUN(testingTB{t: t}, logger.Discard, "127.0.0.1")
	control := &testcontrol.Server{
		DERPMap:          derpMap,
		DNSConfig:        &tailcfg.DNSConfig{Proxied: true},
		MagicDNSDomain:   "scratch.ts.net",
		AllNodesSameUser: true,
		RequireAuth:      *requireAuth,
		Logf:             logger.Discard,
	}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /scratch/approve", func(w http.ResponseWriter, r *http.Request) {
		link := r.URL.Query().Get("url")
		if !strings.Contains(link, "/auth/") || !control.CompleteAuth(link) {
			http.Error(w, "no such sign-in", http.StatusNotFound)
			return
		}
		fmt.Fprintln(w, "approved")
	})
	// A browser opening a sign-in link (the phone's sign-in sheet, the Mac's browser) gets a page, as Tailscale's
	// would show; testcontrol itself has none for it and panics on an unhandled request.
	mux.HandleFunc("GET /auth/", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		fmt.Fprint(w, `<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">`+
			`<body style="font:17px -apple-system,sans-serif;margin:48px 24px;color:#1d1d1f">`+
			`<h2 style="margin:0 0 12px">Scratch tailnet</h2>`+
			`<p style="color:#6a6b70">Sign-in waits for approval on this computer: <code>POST /scratch/approve</code>.</p>`+
			`<p style="color:#6a6b70">No Tailscale account is involved.</p>`)
	})
	mux.Handle("/", control)
	srv := httptest.NewServer(mux)
	control.HTTPTestServer = srv
	fmt.Println(srv.URL)
	sig := make(chan os.Signal, 1)
	signal.Notify(sig, os.Interrupt)
	<-sig
	srv.Close()
	for i := len(t.cleanups) - 1; i >= 0; i-- {
		t.cleanups[i]()
	}
}
