// Command scratch-device is a phone-shaped device on a scratch tailnet (`scratch-control`): its own embedded node,
// signed in by the scratch control's approve call, that reads a pairing QR's payload and pairs through Cicada's node
// over HTTPS, as the phone app does. Development only. It trusts the scratch node's self-signed certificate, which is
// why it refuses any control server but one on this computer.
//
//	go run ./cmd/scratch-device --control http://127.0.0.1:PORT --qr '{"code":"…","url":"https://…","v":1}'
package main

import (
	"bytes"
	"context"
	"crypto/tls"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"time"

	"tailscale.com/envknob"
	"tailscale.com/ipn/store/mem"
	"tailscale.com/logtail"
	"tailscale.com/net/netns"
	"tailscale.com/tsnet"
)

func main() {
	control := flag.String("control", "", "the scratch control server (loopback only)")
	qr := flag.String("qr", "", "the pairing QR's payload")
	name := flag.String("name", "Scratch Phone", "the name this device pairs under")
	flag.Parse()
	// A scratch tailnet never reaches Tailscale: no log upload, no router port mapping (as the node itself).
	envknob.SetNoLogsNoSupport()
	envknob.Setenv("TS_DISABLE_PORTMAPPER", "true")
	logtail.Disable()
	u, err := url.Parse(*control)
	if err != nil || net.ParseIP(u.Hostname()) == nil || !net.ParseIP(u.Hostname()).IsLoopback() {
		fail("--control must be a scratch control server on this computer")
	}
	var payload struct {
		V    int    `json:"v"`
		URL  string `json:"url"`
		Code string `json:"code"`
	}
	if err := json.Unmarshal([]byte(*qr), &payload); err != nil || payload.V != 1 || payload.URL == "" {
		fail("--qr is not a pairing payload with an address")
	}
	netns.SetEnabled(false)
	dir, _ := os.MkdirTemp("", "scratch-device")
	defer os.RemoveAll(dir)
	srv := &tsnet.Server{Dir: filepath.Join(dir, "n"), Hostname: "scratch-phone", ControlURL: *control,
		Store: new(mem.Store), Ephemeral: true, Logf: func(string, ...any) {}}
	defer srv.Close()
	if err := srv.Start(); err != nil {
		fail(err.Error())
	}
	lc, _ := srv.LocalClient()
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	approved := false
	for {
		st, err := lc.StatusWithoutPeers(ctx)
		if err == nil && st.BackendState == "Running" {
			break
		}
		if err == nil && st.AuthURL != "" && !approved {
			resp, err := http.Post(*control+"/scratch/approve?url="+url.QueryEscape(st.AuthURL), "text/plain", nil)
			if err == nil {
				resp.Body.Close()
				approved = resp.StatusCode == 200
			}
		}
		if ctx.Err() != nil {
			fail("the scratch device never joined")
		}
		time.Sleep(200 * time.Millisecond)
	}
	fmt.Println("joined the scratch tailnet as scratch-phone")
	client := &http.Client{Timeout: 30 * time.Second, Transport: &http.Transport{
		DialContext:     srv.Dial,
		TLSClientConfig: &tls.Config{InsecureSkipVerify: true}, // the scratch node's self-signed certificate
	}}
	body, _ := json.Marshal(map[string]string{"code": payload.Code, "name": *name})
	var resp *http.Response
	for i := 0; i < 20; i++ {
		resp, err = client.Post(payload.URL+"/pair", "application/json", bytes.NewReader(body))
		if err == nil {
			break
		}
		time.Sleep(500 * time.Millisecond)
	}
	if err != nil {
		fail("POST /pair through the node: " + err.Error())
	}
	defer resp.Body.Close()
	answer, _ := io.ReadAll(resp.Body)
	var out map[string]any
	_ = json.Unmarshal(answer, &out)
	delete(out, "token") // never printed
	shown, _ := json.Marshal(out)
	fmt.Printf("POST %s/pair -> %d %s\n", payload.URL, resp.StatusCode, shown)
	if resp.StatusCode != 201 {
		os.Exit(1)
	}
}

func fail(msg string) {
	fmt.Fprintln(os.Stderr, "scratch-device:", msg)
	os.Exit(2)
}
