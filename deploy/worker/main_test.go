package main

import (
	"bytes"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func testConfig() config {
	return config{Server: "https://example.org", Token: strings.Repeat("1", 64), Image: "sha256:" + strings.Repeat("a", 64), Engine: "podman"}
}

func TestLocalPolicy(t *testing.T) {
	c := testConfig()
	if !c.valid() {
		t.Fatal("valid registration refused")
	}
	for _, v := range []string{"http://example.org", "https://user@example.org", "https://example.org/run", "https://example.org?param=value"} {
		c.Server = v
		if c.valid() {
			t.Fatalf("unsafe origin %s", v)
		}
	}
	c = testConfig()
	c.Image = "latest"
	if c.valid() {
		t.Fatal("mutable image accepted")
	}
	c = testConfig()
	k, h := strings.Repeat("a", 32), strings.Repeat("0", 64)
	for _, bad := range [][]string{{"shell", k, h, "cpu"}, {"submit", "../key", h, "cpu"}, {"cancel", k, h, "gpu"}, {"submit", k, h, "0"}, {"lookup", k, "-", "cpu"}} {
		if _, err := c.execute(bad[0], bad[1], bad[2], bad[3], nil); err == nil {
			t.Fatal("invalid instruction accepted")
		}
	}
}

func TestPollRetainsUnacknowledgedResult(t *testing.T) {
	c := testConfig()
	id := strings.Repeat("3", 64)
	last := message{strings.Repeat("c", 32), "complete", []byte("response")}
	endpoint := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "POST" || r.URL.Path != "/api/worker" || r.Header.Get("Authorization") != "Bearer "+c.Token ||
			r.Header.Get("X-Solvio-Key") != last.key || r.Header.Get("X-Solvio-Installation") != id ||
			r.Header.Get("X-Solvio-Image") != c.Image || r.Header.Get("X-Solvio-State") != "complete" {
			t.Error("invalid request")
		}
		http.Redirect(w, r, "/other", 307)
	}))
	defer endpoint.Close()
	c.Server = endpoint.URL
	if !c.valid() {
		t.Fatal("loopback blocked")
	}
	got, err := c.poll(id, last, &availability{})
	if err == nil || !bytes.Equal(got.data, last.data) || got.key != last.key {
		t.Fatal("lost unacknowledged result")
	}
}

func TestDeviceProbeFailsClosed(t *testing.T) {
	root := t.TempDir()
	for name, program := range map[string]string{
		"docker": "exit 0", "nvidia-smi": "exit 1", "flock": "exit 0",
		"sha256sum": "cat >/dev/null; echo 1234567890abcdef",
	} {
		if err := os.WriteFile(filepath.Join(root, name), []byte("#!/bin/sh\n"+program+"\n"), 0700); err != nil {
			t.Fatal(err)
		}
	}
	c := testConfig()
	cmd := exec.Command("bash", "-c", driver, "driver.sh", "docker", c.Image, "probe", strings.Repeat("a", 32), strings.Repeat("0", 64), "0")
	cmd.Dir = root
	cmd.Env = append(os.Environ(), "PATH="+root+":"+os.Getenv("PATH"))
	if output, err := cmd.CombinedOutput(); err != nil || string(output) != "busy\n" {
		t.Fatalf("probe failed open: %q %v", output, err)
	}
}
