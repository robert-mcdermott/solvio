package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

var id = strings.Repeat("3", 64)
var one = strings.Repeat("a", 32)

// A server with one file, which can go wrong in several ways.
type server struct {
	data   []byte
	asked  []string
	status int // Answer every request for a part this way.
	cut    int // Break the connection after this many bytes of the next part.
	remove []string
	listed []string
}

func (s *server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.Header.Get("Authorization") != "Bearer "+strings.Repeat("1", 64) || r.Header.Get("X-Solvio-Installation") != id {
		w.WriteHeader(403)
		return
	}
	if r.URL.Path == "/api/worker/files" {
		var said struct{ Files []string }
		json.NewDecoder(r.Body).Decode(&said)
		s.listed = said.Files
		json.NewEncoder(w).Encode(map[string][]string{"remove": s.remove})
		return
	}
	offset, _ := strconv.Atoi(r.Header.Get("X-Solvio-Offset"))
	s.asked = append(s.asked, r.Header.Get("X-Solvio-Offset"))
	if s.status != 0 {
		w.WriteHeader(s.status)
		return
	}
	part := s.data[offset:min(len(s.data), offset+filePart)]
	w.Header().Set("Content-Length", fmt.Sprint(len(part)))
	if s.cut > 0 {
		part, s.cut = part[:s.cut], 0
	}
	w.Write(part)
}

func setup(t *testing.T, data []byte) (*server, config, *shelf, []byte) {
	home, err := os.Getwd()
	if err != nil || os.Chdir(t.TempDir()) != nil {
		t.Fatal("no folder for this test")
	}
	t.Cleanup(func() { os.Chdir(home) })
	s := &server{data: data}
	endpoint := httptest.NewServer(s)
	t.Cleanup(endpoint.Close)
	c := codeConfig()
	c.Server = endpoint.URL
	if !c.valid() || *c.Code.FilesGB != 50 {
		t.Fatal("unexpected standard space for files")
	}
	return s, c, &shelf{checked: map[string]time.Time{}}, list(data)
}

func list(files ...[]byte) []byte {
	var all []stored
	for _, data := range files {
		all = append(all, stored{sum(data), int64(len(data))})
	}
	b, _ := json.Marshal(all)
	return b
}

func TestFileIsFetchedOnceAndChecked(t *testing.T) {
	data := bytes.Repeat([]byte("solvio,"), filePart/5)
	s, c, k, wanted := setup(t, data)
	why, err := k.collect(c, id, one, wanted)
	if err != nil || why != "" || k.job != one || len(k.files) != 1 || !k.report {
		t.Fatalf("not fetched: %q %v", why, err)
	}
	path := filepath.Join(folder, sum(data))
	saved, _ := os.ReadFile(path)
	info, _ := os.Stat(path)
	if !bytes.Equal(saved, data) || info.Mode().Perm() != 0444 {
		t.Fatal("wrong copy")
	}
	if got := strings.Join(s.asked, " "); got != "0 "+fmt.Sprint(filePart) {
		t.Fatalf("asked for %s", got)
	}
	// The next question uses the copy, also after a restart.
	for _, k := range []*shelf{k, {checked: map[string]time.Time{}}} {
		if why, err = k.collect(c, id, strings.Repeat("b", 32), wanted); err != nil || why != "" || len(s.asked) != 2 {
			t.Fatal("fetched again")
		}
	}
	// A copy that changed on this machine is replaced.
	os.Chmod(path, 0600)
	os.WriteFile(path, bytes.Repeat([]byte("x"), len(data)), 0600)
	os.Chtimes(path, time.Now().Add(time.Second), time.Now().Add(time.Second))
	if why, err = k.collect(c, id, one, wanted); err != nil || why != "" || len(s.asked) != 4 {
		t.Fatalf("used a changed copy: %q %v", why, err)
	}
	if saved, _ = os.ReadFile(path); !bytes.Equal(saved, data) {
		t.Fatal("changed copy stayed")
	}
}

func TestInterruptedFileContinues(t *testing.T) {
	data := bytes.Repeat([]byte("solvio,"), filePart/5)
	s, c, k, wanted := setup(t, data)
	s.cut = 1000
	if _, err := k.collect(c, id, one, wanted); err == nil || k.job != "" {
		t.Fatal("incomplete file accepted")
	}
	// Another process continues with what is on the disk.
	k = &shelf{checked: map[string]time.Time{}}
	if why, err := k.collect(c, id, one, wanted); err != nil || why != "" {
		t.Fatalf("did not continue: %q %v", why, err)
	}
	if got := strings.Join(s.asked, " "); got != fmt.Sprintf("0 1000 %d", 1000+filePart) {
		t.Fatalf("asked for %s", got)
	}
}

func TestWrongFileIsNeverUsed(t *testing.T) {
	s, c, k, wanted := setup(t, []byte("right contents"))
	s.data = []byte("wrong contents")
	why, err := k.collect(c, id, one, wanted)
	if err != nil || why != "damaged" || k.job != "" || len(s.asked) != 2 {
		t.Fatalf("wrong file: %q %v %v", why, err, s.asked)
	}
	if found, _ := shelved(); len(found) != 0 {
		t.Fatal("wrong file kept")
	}
	for _, bad := range []string{"", "[]", `[{"sha256":"../x","size":1}]`, `[{"sha256":"` + id + `","size":0}]`,
		`[{"sha256":"` + id + `","size":1},{"sha256":"` + id + `","size":1}]`} {
		if _, err := k.collect(c, id, one, []byte(bad)); err == nil {
			t.Fatalf("accepted %s", bad)
		}
	}
}

func TestFetchStopsWithItsJobAndGivesUpOnABrokenStore(t *testing.T) {
	s, c, k, wanted := setup(t, []byte("contents"))
	s.status = 409
	if _, err := k.collect(c, id, one, wanted); err != errStopped {
		t.Fatalf("went on: %v", err)
	}
	s.status = 503
	for i := range 7 {
		if why, err := k.collect(c, id, one, wanted); err == nil || why != "" {
			t.Fatalf("gave up after %d", i)
		}
	}
	if why, err := k.collect(c, id, one, wanted); err != nil || why != "unavailable" {
		t.Fatalf("kept trying: %q %v", why, err)
	}
}

func TestSpaceForFiles(t *testing.T) {
	_, c, k, _ := setup(t, nil)
	none, some := 0, 1
	c.Code.FilesGB = &none
	if c.space() != 0 {
		t.Fatal("space on a worker that refuses files")
	}
	if why, _ := k.collect(c, id, one, list([]byte("x"))); why != "space" {
		t.Fatal("stored a file without space")
	}
	c.Code.FilesGB = &some
	if room := c.space(); room <= 0 || room > 1<<30 {
		t.Fatalf("space %d", room)
	}
	// Two files of 400 MB leave no room for a third. The one that waited longest goes.
	for i, name := range []string{"a", "b"} {
		path := filepath.Join(folder, strings.Repeat(name, 64))
		file, _ := os.Create(path)
		file.Truncate(400 << 20)
		file.Close()
		at := time.Now().Add(time.Duration(i-5) * time.Hour)
		os.Chtimes(path, at, at)
	}
	wanted := []stored{{strings.Repeat("c", 64), 400 << 20}}
	if !k.makeRoom(c, wanted) {
		t.Fatal("no room made")
	}
	if found, _ := shelved(); len(found) != 1 || found[0].Name() != strings.Repeat("b", 64) {
		t.Fatalf("removed the wrong file: %v", found)
	}
	// A file that this job needs stays.
	wanted = append(wanted, stored{strings.Repeat("b", 64), 400 << 20}, stored{strings.Repeat("d", 64), 400 << 20})
	if k.makeRoom(c, wanted) {
		t.Fatal("found room for more than fits")
	}
	if found, _ := shelved(); len(found) != 1 {
		t.Fatal("removed a file of this job")
	}
}

func TestCopiesGoWhenTheyAreDeletedOrUnused(t *testing.T) {
	s, c, k, wanted := setup(t, []byte("contents"))
	k.collect(c, id, one, wanted)
	os.WriteFile(filepath.Join(folder, "notes.txt"), []byte("not ours"), 0600)
	k.tend(c, id)
	if len(s.listed) != 1 || s.listed[0] != sum(s.data) || k.report {
		t.Fatalf("listed %v", s.listed)
	}
	s.listed = nil
	k.tend(c, id)
	if s.listed != nil {
		t.Fatal("reported again without a reason")
	}
	s.remove, k.report = []string{sum(s.data), "../agent.json"}, true
	k.tend(c, id)
	if found, _ := shelved(); len(found) != 0 {
		t.Fatal("deleted file kept")
	}
	s.remove = nil
	k.collect(c, id, one, wanted)
	path := filepath.Join(folder, sum(s.data))
	old := time.Now().Add(-unusedAfter - time.Hour)
	os.Chtimes(path, old, old)
	// The server is out of reach, and old files still go.
	c.Server, k.next = "http://127.0.0.1:1", time.Time{}
	k.tend(c, id)
	if _, err := os.Stat(path); !os.IsNotExist(err) {
		t.Fatal("unused file kept")
	}
	if _, err := os.Stat(filepath.Join(folder, "notes.txt")); err != nil {
		t.Fatal("removed a file of someone else")
	}
}

func TestPollFetchesFilesBeforeTheJob(t *testing.T) {
	data := []byte("contents")
	files, c, k, wanted := setup(t, data)
	kept = k
	var held []string
	endpoint := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/worker" {
			files.ServeHTTP(w, r)
			return
		}
		held = append(held, r.Header.Get("X-Solvio-Held")+r.Header.Get("X-Solvio-Why"))
		w.Header().Set("X-Solvio-Action", "files")
		w.Header().Set("X-Solvio-Check", "files")
		w.Header().Set("X-Solvio-Key", one)
		if space, _ := strconv.ParseInt(r.Header.Get("X-Solvio-Files"), 10, 64); space <= 0 {
			t.Error("space not reported")
		}
		if r.Header.Get("X-Solvio-Key") != "" {
			w.Header().Set("X-Solvio-Action", "ack")
			return
		}
		w.Write(wanted)
	}))
	defer endpoint.Close()
	c.Server = endpoint.URL
	next, err := c.poll(id, message{}, &availability{})
	if err != nil || next.state != "transferring" || kept.job != one {
		t.Fatalf("files not fetched: %+v %v", next, err)
	}
	files.data = []byte("another!")
	wanted = list([]byte("missing!"))
	if next, err = c.poll(id, next, &availability{}); err != nil || next.state != "failed" || next.why != "damaged" {
		t.Fatalf("problem not reported: %+v %v", next, err)
	}
	if next, err = c.poll(id, next, &availability{}); err != nil || next.key != "" || kept.job != "" {
		t.Fatalf("job not closed: %+v %v", next, err)
	}
	if strings.Join(held, " ") != " "+one+" "+one+"damaged" {
		t.Fatalf("said %q", held)
	}
}

// The program sees only the files of its own job, and can't change them.
func TestFilesAreMountedReadOnly(t *testing.T) {
	root := t.TempDir()
	h := "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
	for name, program := range map[string]string{
		"docker": `[ "$1" = create ] && printf '%s\n' "$@" >created; exit 0`,
		"flock":  "exit 0", "gzip": "exit 0",
		"sha256sum": `case "$1" in -c) exit 0;; esac; cat >/dev/null; echo 1234567890abcdef`,
	} {
		if err := os.WriteFile(filepath.Join(root, name), []byte("#!/bin/sh\n"+program+"\n"), 0700); err != nil {
			t.Fatal(err)
		}
	}
	os.Mkdir(filepath.Join(root, folder), 0700)
	for _, name := range []string{"a", "b"} {
		os.WriteFile(filepath.Join(root, folder, strings.Repeat(name, 64)), nil, 0444)
	}
	p := codeConfig().Code
	p.valid("")
	run := func(key string, files ...string) (string, error) {
		args := []string{"-c", driver, "driver.sh", "docker", p.Image, "submit", strings.Repeat(key, 32), h, "cpu"}
		cmd := exec.Command("bash", append(append(args, p.args()...), files...)...)
		cmd.Dir = root
		cmd.Env = append(os.Environ(), "PATH="+root+":"+os.Getenv("PATH"))
		out, err := cmd.CombinedOutput()
		return string(out), err
	}
	if out, err := run("a", strings.Repeat("a", 64)); err != nil {
		t.Fatalf("submit failed: %q %v", out, err)
	}
	b, _ := os.ReadFile(filepath.Join(root, "created"))
	made := string(b)
	inside := "/files/" + strings.Repeat("a", 64)
	if !strings.Contains(made, inside+":"+inside+":ro") || strings.Contains(made, "/files/"+strings.Repeat("b", 64)) {
		t.Fatalf("wrong files: %s", made)
	}
	for _, bad := range []string{"../../etc/passwd", strings.Repeat("c", 64)} {
		os.Remove(filepath.Join(root, "created"))
		if _, err := run("d", bad); err == nil {
			t.Fatalf("accepted %s", bad)
		}
		if _, err := os.Stat(filepath.Join(root, "created")); !os.IsNotExist(err) {
			t.Fatalf("container created for %s", bad)
		}
	}
}

// Only an image that can open single-cell files says so, and the worker asks the engine once.
func TestWorkerSaysWhetherItsImageOpensSingleCellFiles(t *testing.T) {
	defer func() { single.known, single.cells = false, false }()
	for said, expected := range map[string]bool{"1": true, "": false, "<no value>": false} {
		single.known, single.cells = false, false
		folder := t.TempDir()
		engine, asked := filepath.Join(folder, "docker"), filepath.Join(folder, "asked")
		script := fmt.Sprintf("#!/bin/sh\necho x >> '%s'\necho '%s'\n", asked, said)
		if err := os.WriteFile(engine, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		c := config{Engine: engine, Code: &codePolicy{Image: "sha256:" + strings.Repeat("a", 64)}}
		if c.cells() != expected || c.cells() != expected {
			t.Fatalf("a label of %q should give %v", said, expected)
		}
		if data, _ := os.ReadFile(asked); len(data) != 2 {
			t.Fatalf("the engine was asked %d times", len(data)/2)
		}
	}
}
