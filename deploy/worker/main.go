// A single-slot outbound Linux agent. The server cannot choose a command,
// an image, a path, the container runtime, resource limits or the physical GPU.
package main

import (
	"bytes"
	"context"
	"crypto/rand"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"syscall"
	"time"
)

//go:embed driver.sh
var driver string

// The owner of this machine opts in to generated programs and sets their limits.
// Without this section the agent refuses them. The server can ask for less time.
type codePolicy struct {
	Image    string
	Runtime  string
	CPUs     int
	MemoryMB int
	Seconds  int
	// Space for stored files that programs read. Zero refuses them.
	FilesGB *int
}
type config struct {
	Server string
	Socket string // The private end of an SSH connection, used instead of the network.
	Token  string
	Image  string
	Engine string
	GPU    *int
	Code   *codePolicy
}

// Whether the image for programs can open single-cell files. It says so in a label, which older
// images lack. The image can't change while the agent runs, so one answer is enough.
var single struct{ known, cells bool }

func (c config) cells() bool {
	if !single.known {
		ctx, stop := context.WithTimeout(context.Background(), 8*time.Second)
		defer stop()
		out, err := exec.CommandContext(ctx, c.Engine, "image", "inspect", "--format", `{{index .Config.Labels "solvio.cells"}}`, c.Code.Image).Output()
		single.known, single.cells = err == nil, err == nil && string(bytes.TrimSpace(out)) == "1"
	}
	return single.cells
}

type message struct {
	key, state string
	data       []byte
	why        string
}

var client = &http.Client{Timeout: 25 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
var sha = regexp.MustCompile("^[0-9a-f]{64}$")
var job = regexp.MustCompile("^[0-9a-f]{32}$")
var runtimeName = regexp.MustCompile("^[a-z][a-z0-9-]{0,31}$")

func image(id string) bool { return strings.HasPrefix(id, "sha256:") && sha.MatchString(id[7:]) }

func (p *codePolicy) valid(numeric string) bool {
	if p == nil {
		return true
	}
	for field, standard := range map[*int]int{&p.CPUs: 4, &p.MemoryMB: 8192, &p.Seconds: 600} {
		if *field == 0 {
			*field = standard
		}
	}
	if p.FilesGB == nil {
		standard := 50
		p.FilesGB = &standard
	}
	if p.Runtime == "" {
		p.Runtime = "default"
	}
	return image(p.Image) && p.Image != numeric && runtimeName.MatchString(p.Runtime) && p.CPUs >= 1 && p.CPUs <= 64 &&
		p.MemoryMB >= 512 && p.MemoryMB <= 262144 && p.Seconds >= 10 && p.Seconds <= 3600 &&
		*p.FilesGB >= 0 && *p.FilesGB <= 100000
}

func (c config) valid() bool {
	u, e := url.Parse(c.Server)
	if e != nil || u.User != nil || u.Hostname() == "" || u.RawQuery != "" || u.Fragment != "" || u.Path != "" {
		return false
	}
	if u.Scheme != "https" && !(u.Scheme == "http" && (u.Hostname() == "127.0.0.1" || u.Hostname() == "::1")) {
		return false
	}
	if c.Socket != "" && (!filepath.IsAbs(c.Socket) || u.Scheme != "http") {
		return false
	}
	// A worker can run generated programs only, and then has no image for built-in ones.
	return sha.MatchString(c.Token) && (image(c.Image) || c.Image == "" && c.Code != nil) && c.Code.valid(c.Image) && (c.Engine == "docker" || c.Engine == "podman") && (c.GPU == nil || (*c.GPU >= 0 && *c.GPU < 64))
}
func (c config) execute(action, key, hash, device, kind string, input []byte, files ...string) (message, error) {
	if !job.MatchString(key) || !sha.MatchString(hash) || (action != "submit" && action != "lookup" && action != "cancel") {
		return message{}, errors.New("invalid instruction")
	}
	if device == "gpu" && c.GPU != nil {
		device = strconv.Itoa(*c.GPU)
	} else if device != "cpu" {
		return message{}, errors.New("unapproved device")
	}
	args := []string{"-c", driver, "driver.sh", c.Engine, c.Image, action, key, hash, device}
	switch kind {
	case "numeric":
		if c.Image == "" {
			return message{}, errors.New("built-in analyses are not enabled on this worker")
		}
	case "code":
		if c.Code == nil {
			log.Print("generated code is not enabled on this worker")
			return message{key: key, state: "failed"}, nil
		}
		if device != "cpu" {
			return message{}, errors.New("unapproved device")
		}
		args[4] = c.Code.Image
		args = append(append(args, c.Code.args()...), files...)
	default:
		return message{}, errors.New("unknown job kind")
	}
	ctx, stop := context.WithTimeout(context.Background(), 30*time.Second)
	defer stop()
	cmd := exec.CommandContext(ctx, "bash", args...)
	cmd.Stdin = bytes.NewReader(input)
	stdout, err := cmd.Output()
	if err != nil {
		return message{}, fmt.Errorf("worker driver: %w", err)
	}
	line, body, _ := bytes.Cut(stdout, []byte("\n"))
	state := string(line)
	switch state {
	case "complete", "failed", "cancelled", "running", "missing":
	case "absent":
		state = "missing"
	case "busy":
		return message{}, nil
	default:
		return message{}, errors.New("unknown local status")
	}
	return message{key: key, state: state, data: body}, nil
}
func (p *codePolicy) args() []string {
	return []string{"code", strconv.Itoa(p.CPUs), strconv.Itoa(p.MemoryMB), strconv.Itoa(p.Seconds), p.Runtime}
}

// Remove generated programs that outlived their limit, even if the server is
// unreachable or this agent was restarted while one was running.
func (c config) reap() error {
	if c.Code == nil {
		return nil
	}
	ctx, stop := context.WithTimeout(context.Background(), 30*time.Second)
	defer stop()
	args := []string{"-c", driver, "driver.sh", c.Engine, c.Code.Image, "reap", strings.Repeat("0", 32), strings.Repeat("0", 64), "cpu"}
	return exec.CommandContext(ctx, "bash", append(args, c.Code.args()...)...).Run()
}
func (c config) free() bool {
	if c.GPU == nil {
		return false
	}
	ctx, stop := context.WithTimeout(context.Background(), 8*time.Second)
	defer stop()
	out, err := exec.CommandContext(ctx, "nvidia-smi", "-i", strconv.Itoa(*c.GPU), "--query-compute-apps=pid", "--format=csv,noheader").Output()
	return err == nil && len(bytes.TrimSpace(out)) == 0
}

// Keep idle heartbeats cheap on hosts where the driver takes seconds to wake.
// The local driver also checks again immediately before creating a GPU job.
type availability struct {
	until time.Time
	free  bool
}

func (a *availability) ready(c config) bool {
	if time.Now().After(a.until) {
		a.free = c.free()
		a.until = time.Now().Add(15 * time.Second)
	}
	return a.free
}
func (c config) poll(install string, last message, gpu *availability) (message, error) {
	req, e := c.request("POST", "/api/worker", install, last.data)
	if e != nil {
		return last, e
	}
	req.Header.Set("X-Solvio-Parts", "1")
	if c.Code != nil {
		req.Header.Set("X-Solvio-Code", c.Code.Image)
		req.Header.Set("X-Solvio-Files", strconv.FormatInt(c.space(), 10))
		if c.cells() {
			req.Header.Set("X-Solvio-Cells", "1")
		}
	}
	if kept.job != "" {
		req.Header.Set("X-Solvio-Held", kept.job)
	}
	if last.key == "" {
		if e := resume(req.Header); e != nil {
			return last, e
		}
	}
	if last.key != "" {
		req.Header.Set("X-Solvio-Key", last.key)
		req.Header.Set("X-Solvio-State", last.state)
		if last.why != "" {
			req.Header.Set("X-Solvio-Why", last.why)
		}
	} else if gpu.ready(c) {
		req.Header.Set("X-Solvio-Free", "yes")
	}
	// Allow for a large result on a slow connection.
	sender := *client
	sender.Timeout += time.Duration(len(last.data)/200_000) * time.Second
	res, e := sender.Do(req)
	if e != nil {
		return last, e
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return last, fmt.Errorf("poll HTTP %d", res.StatusCode)
	}
	data, e := io.ReadAll(io.LimitReader(res.Body, 2_100_001))
	if e != nil || len(data) > 2_100_000 {
		return last, errors.New("incomplete or oversized input")
	}
	if res.Header.Get("X-Solvio-Check") == "files" {
		kept.report = true
	}
	action := res.Header.Get("X-Solvio-Action")
	if action == "idle" {
		return message{}, nil
	}
	if action == "files" {
		key := res.Header.Get("X-Solvio-Key")
		why, e := kept.collect(c, install, key, data)
		if e != nil {
			return message{}, e
		}
		if why != "" {
			return message{key: key, state: "failed", why: why}, nil
		}
		return message{state: "transferring"}, nil
	}
	if action == "part" {
		data, e = receive(res.Header, data)
		if e != nil {
			return last, e
		}
		if data == nil {
			return message{state: "transferring"}, nil
		}
		action = "submit"
	}
	if action == "cancel" || action == "lookup" || action == "ack" {
		os.Remove(incoming)
	}
	if action == "ack" {
		if job.MatchString(last.key) && last.state != "running" {
			os.RemoveAll(filepath.Join("jobs", last.key))
			kept.job, kept.files = "", nil
		}
		return message{}, nil
	}
	gpu.until = time.Time{}
	kind := res.Header.Get("X-Solvio-Kind")
	if kind == "" {
		kind = "numeric"
	}
	var files []string
	if kept.job == res.Header.Get("X-Solvio-Key") {
		files = kept.files
	}
	return c.execute(action, res.Header.Get("X-Solvio-Key"), res.Header.Get("X-Solvio-Checksum"), res.Header.Get("X-Solvio-Device"), kind, data, files...)
}
func identity() string {
	b, e := os.ReadFile("installation")
	if os.IsNotExist(e) {
		b = make([]byte, 32)
		if _, e = rand.Read(b); e != nil {
			log.Fatal(e)
		}
		b = []byte(hex.EncodeToString(b))
		if e = os.WriteFile("installation", b, 0600); e != nil {
			log.Fatal(e)
		}
	}
	if !sha.Match(b) {
		log.Fatal("invalid installation identity")
	}
	return string(b)
}
func main() {
	file := flag.String("config", "agent.json", "private registration file")
	state := flag.String("state", "state", "private persistent directory")
	flag.Parse()
	info, e := os.Stat(*file)
	if e != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0077 != 0 {
		log.Fatal("private agent file required (0600)")
	}
	var c config
	b, e := os.ReadFile(*file)
	if e != nil || json.Unmarshal(b, &c) != nil || !c.valid() {
		log.Fatal("invalid registration")
	}
	if os.MkdirAll(*state, 0700) != nil || os.Chdir(*state) != nil {
		log.Fatal("invalid state directory")
	}
	info, e = os.Stat(".")
	if e != nil || info.Mode().Perm()&0077 != 0 {
		log.Fatal("private state directory required")
	}
	lock, e := os.OpenFile("agent.lock", os.O_CREATE|os.O_RDWR, 0600)
	if e != nil || syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB) != nil {
		log.Fatal("agent state already in use")
	}
	defer lock.Close()
	if c.Socket != "" {
		dialer := &net.Dialer{Timeout: 10 * time.Second}
		client.Transport = &http.Transport{DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			return dialer.DialContext(ctx, "unix", c.Socket)
		}}
	}
	if c.Image != "" && exec.Command(c.Engine, "image", "inspect", c.Image).Run() != nil {
		log.Fatal("install the approved image before starting")
	}
	if c.Code != nil {
		if exec.Command(c.Engine, "image", "inspect", c.Code.Image).Run() != nil {
			log.Fatal("install the generated code image before starting")
		}
		go func() {
			for {
				if err := c.reap(); err != nil {
					log.Printf("overdue job check: %v", err)
				}
				time.Sleep(15 * time.Second)
			}
		}()
	}
	install := identity()
	var last message
	var gpu availability
	delay := time.Second
	for {
		next, err := c.poll(install, last, &gpu)
		if err != nil {
			log.Print(err)
			delay = min(15*time.Second, delay*2)
		} else {
			if next.state == "transferring" && last.state != "transferring" {
				log.Print("transferring verified input")
			} else if next.state != last.state && next.state != "" {
				log.Printf("step %s %s", next.key, next.state)
			}
			delay = time.Second
			if next.state == "running" {
				delay = 400 * time.Millisecond
			}
			if next.state != "" && next.state != "running" {
				delay = 10 * time.Millisecond
			}
		}
		last = next
		kept.tend(c, install)
		time.Sleep(delay)
	}
}
