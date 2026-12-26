// A single-slot outbound Linux agent. The server cannot choose a command,
// an image, a path, the container runtime or the physical GPU.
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

type config struct {
	Server string
	Token  string
	Image  string
	Engine string
	GPU    *int
}
type message struct {
	key, state string
	data       []byte
}

var client = &http.Client{Timeout: 25 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
var sha = regexp.MustCompile("^[0-9a-f]{64}$")
var job = regexp.MustCompile("^[0-9a-f]{32}$")

func (c config) valid() bool {
	u, e := url.Parse(c.Server)
	if e != nil || u.User != nil || u.Hostname() == "" || u.RawQuery != "" || u.Fragment != "" || u.Path != "" {
		return false
	}
	if u.Scheme != "https" && !(u.Scheme == "http" && (u.Hostname() == "127.0.0.1" || u.Hostname() == "::1")) {
		return false
	}
	return sha.MatchString(c.Token) && strings.HasPrefix(c.Image, "sha256:") &&
		sha.MatchString(c.Image[7:]) && (c.Engine == "docker" || c.Engine == "podman") && (c.GPU == nil || (*c.GPU >= 0 && *c.GPU < 64))
}
func (c config) execute(action, key, hash, device string, input []byte) (message, error) {
	if !job.MatchString(key) || !sha.MatchString(hash) || (action != "submit" && action != "lookup" && action != "cancel") {
		return message{}, errors.New("invalid instruction")
	}
	if device == "gpu" && c.GPU != nil {
		device = strconv.Itoa(*c.GPU)
	} else if device != "cpu" {
		return message{}, errors.New("unapproved device")
	}
	ctx, stop := context.WithTimeout(context.Background(), 30*time.Second)
	defer stop()
	cmd := exec.CommandContext(ctx, "bash", "-c", driver, "driver.sh", c.Engine, c.Image, action, key, hash, device)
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
	return message{key, state, body}, nil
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
	req, e := http.NewRequest("POST", c.Server+"/api/worker", bytes.NewReader(last.data))
	if e != nil {
		return last, e
	}
	req.Header.Set("Authorization", "Bearer "+c.Token)
	req.Header.Set("X-Solvio-Installation", install)
	req.Header.Set("X-Solvio-Image", c.Image)
	req.Header.Set("X-Solvio-Parts", "1")
	if last.key == "" {
		if e := resume(req.Header); e != nil {
			return last, e
		}
	}
	if last.key != "" {
		req.Header.Set("X-Solvio-Key", last.key)
		req.Header.Set("X-Solvio-State", last.state)
	} else if gpu.ready(c) {
		req.Header.Set("X-Solvio-Free", "yes")
	}
	res, e := client.Do(req)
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
	action := res.Header.Get("X-Solvio-Action")
	if action == "idle" {
		return message{}, nil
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
		}
		return message{}, nil
	}
	gpu.until = time.Time{}
	return c.execute(action, res.Header.Get("X-Solvio-Key"), res.Header.Get("X-Solvio-Checksum"), res.Header.Get("X-Solvio-Device"), data)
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
	if exec.Command(c.Engine, "image", "inspect", c.Image).Run() != nil {
		log.Fatal("install the approved image before starting")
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
		time.Sleep(delay)
	}
}
