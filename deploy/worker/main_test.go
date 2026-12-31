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
		if _, err := c.execute(bad[0], bad[1], bad[2], bad[3], "numeric", nil); err == nil {
			t.Fatal("invalid instruction accepted")
		}
	}
}

func TestPollRetainsUnacknowledgedResult(t *testing.T) {
	c := testConfig()
	id := strings.Repeat("3", 64)
	last := message{key: strings.Repeat("c", 32), state: "complete", data: []byte("response")}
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

func codeConfig() config {
	c := testConfig()
	c.Code = &codePolicy{Image: "sha256:" + strings.Repeat("b", 64)}
	return c
}

func TestCodePolicy(t *testing.T) {
	c := codeConfig()
	if !c.valid() || c.Code.CPUs != 4 || c.Code.MemoryMB != 8192 || c.Code.Seconds != 600 || c.Code.Runtime != "default" {
		t.Fatalf("unexpected standard limits %+v", c.Code)
	}
	for name, change := range map[string]func(*codePolicy){
		"mutable image":  func(p *codePolicy) { p.Image = "latest" },
		"numeric image":  func(p *codePolicy) { p.Image = c.Image },
		"runtime option": func(p *codePolicy) { p.Runtime = "runc --privileged" },
		"no memory":      func(p *codePolicy) { p.MemoryMB = 1 },
		"no limit":       func(p *codePolicy) { p.Seconds = 100000 },
		"negative":       func(p *codePolicy) { p.CPUs = -1 },
	} {
		c := codeConfig()
		change(c.Code)
		if c.valid() {
			t.Fatalf("accepted %s", name)
		}
	}
}

func TestCodeNeedsLocalPermission(t *testing.T) {
	k, h := strings.Repeat("a", 32), strings.Repeat("0", 64)
	c := testConfig()
	if m, err := c.execute("submit", k, h, "cpu", "code", nil); err != nil || m.state != "failed" || m.key != k {
		t.Fatalf("program not refused: %+v %v", m, err)
	}
	c = codeConfig()
	gpu := 0
	c.GPU = &gpu
	if !c.valid() {
		t.Fatal("valid registration refused")
	}
	for _, bad := range [][]string{{"gpu", "code"}, {"cpu", "shell"}, {"cpu", ""}} {
		if _, err := c.execute("submit", k, h, bad[0], bad[1], nil); err == nil {
			t.Fatalf("accepted %v", bad)
		}
	}
}

func TestCodeOnlyWorkerAndPrivateSocket(t *testing.T) {
	k, h := strings.Repeat("a", 32), strings.Repeat("0", 64)
	c := codeConfig()
	c.Image = ""
	if !c.valid() {
		t.Fatal("a worker for generated programs only was refused")
	}
	if _, err := c.execute("submit", k, h, "cpu", "numeric", nil); err == nil {
		t.Fatal("built-in analysis accepted without its image")
	}
	c.Code = nil
	if c.valid() {
		t.Fatal("accepted a worker that can run nothing")
	}
	c = codeConfig()
	c.Server, c.Socket = "http://127.0.0.1", "/home/a/.solvio-worker/solvio.sock"
	if !c.valid() {
		t.Fatal("private socket refused")
	}
	c.Socket = "solvio.sock"
	if c.valid() {
		t.Fatal("relative socket accepted")
	}
	c.Server, c.Socket = "https://example.org", "/a/solvio.sock"
	if c.valid() {
		t.Fatal("socket accepted beside a network address")
	}
}

// Record the exact container command without a container engine.
func TestCodeContainerLimits(t *testing.T) {
	root := t.TempDir()
	h := "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
	for name, program := range map[string]string{
		"docker": `[ "$1" = create ] && printf '%s\n' "$@" >created
[ "$1" = start ] && (: >&9) 2>/dev/null && touch held
exit 0`,
		"flock": "exit 0", "gzip": "exit 0",
		"sha256sum": `case "$1" in -c) exit 0;; esac; cat >/dev/null; echo 1234567890abcdef`,
	} {
		if err := os.WriteFile(filepath.Join(root, name), []byte("#!/bin/sh\n"+program+"\n"), 0700); err != nil {
			t.Fatal(err)
		}
	}
	run := func(key, runtime string, extra ...string) string {
		p := codeConfig().Code
		p.valid("")
		p.Runtime, p.MemoryMB = runtime, 1024
		args := []string{"-c", driver, "driver.sh", "docker", p.Image, "submit", strings.Repeat(key, 32), h, "cpu"}
		cmd := exec.Command("bash", append(args, extra...)...)
		if extra == nil {
			cmd = exec.Command("bash", append(args, p.args()...)...)
		}
		cmd.Dir = root
		cmd.Env = append(os.Environ(), "PATH="+root+":"+os.Getenv("PATH"))
		if out, err := cmd.CombinedOutput(); err != nil || string(out) != "running\n" {
			t.Fatalf("submit failed: %q %v", out, err)
		}
		made, err := os.ReadFile(filepath.Join(root, "created"))
		if err != nil {
			t.Fatal(err)
		}
		return " " + strings.Join(strings.Fields(string(made)), " ") + " "
	}
	made := run("a", "default")
	for _, want := range []string{
		"--network none", "--read-only", "--cap-drop ALL", "--security-opt no-new-privileges", "--user 65532:65532",
		"--cpus 4", "--memory 1024m", "--memory-swap 1024m", "--pids-limit 256", "size=512m", "--ulimit core=0:0",
		"SOLVIO_SECONDS=600", "--log-opt max-size=64m", "--pull never", "solvio.kind=code",
	} {
		if !strings.Contains(made, want) {
			t.Errorf("missing %s", want)
		}
	}
	if strings.Contains(made, "--runtime") {
		t.Error("runtime set without being named")
	}
	if !strings.Contains(run("b", "runsc"), " --runtime runsc ") {
		t.Error("named runtime ignored")
	}
	if _, err := os.Stat(filepath.Join(root, "held")); !os.IsNotExist(err) {
		t.Error("container start inherited the driver lock")
	}
	// Built-in jobs keep their original limits.
	numeric := run("c", "default", "numeric")
	if !strings.Contains(numeric, "--memory 768m --pids-limit 96") || strings.Contains(numeric, "solvio.kind=code") {
		t.Errorf("numeric limits changed: %s", numeric)
	}
}
