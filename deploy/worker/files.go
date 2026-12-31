package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"syscall"
	"time"
)

// Stored files that are too large to travel inside a job. The server names the
// files of one job by checksum. This worker fetches them, checks them and keeps
// them for later questions. A program sees only the files of its own job.
const folder = "files"
const filePart = 16 << 20 // Keep in step with solvio/large_files.py.
const unusedAfter = 14 * 24 * time.Hour
const partialAfter = 24 * time.Hour
const maxKept = 1000

type stored struct {
	SHA256 string
	Size   int64
}

// The state of this process. The directory lock allows only one.
type shelf struct {
	job      string // The job whose files are ready.
	files    []string
	checked  map[string]time.Time // Checksums that matched, with the time stamp of the file.
	failures int                  // Failed requests in a row for one file, without any progress.
	report   bool                 // The server has to hear what is here.
	next     time.Time
}

var kept = &shelf{checked: map[string]time.Time{}, report: true}

var errStopped = errors.New("the job no longer needs its files")
var errUnavailable = errors.New("Solvio could not read a stored file")

func (c config) room() int64 {
	if c.Code == nil || c.Code.FilesGB == nil {
		return 0
	}
	return int64(*c.Code.FilesGB) << 30
}

// What is here, the least recently used first.
func shelved() ([]os.FileInfo, int64) {
	entries, err := os.ReadDir(folder)
	if err != nil {
		return nil, 0
	}
	var found []os.FileInfo
	var total int64
	for _, entry := range entries {
		info, err := entry.Info()
		if err == nil && info.Mode().IsRegular() && sha.MatchString(strings.TrimSuffix(info.Name(), ".part")) {
			found = append(found, info)
			total += info.Size()
		}
	}
	slices.SortFunc(found, func(a, b os.FileInfo) int { return a.ModTime().Compare(b.ModTime()) })
	return found, total
}

// Free bytes on this disk beyond a tenth of it, or 10 GiB on a large one.
func spare() int64 {
	var disk syscall.Statfs_t
	if syscall.Statfs(".", &disk) != nil {
		return 0
	}
	block := int64(disk.Bsize)
	return int64(disk.Bavail)*block - min(int64(disk.Blocks)*block/10, 10<<30)
}

// The space that the files of one job can have, if everything else here goes.
func (c config) space() int64 {
	limit := c.room()
	if limit == 0 {
		return 0
	}
	_, used := shelved()
	return max(0, min(limit, spare()+used))
}

func (s *shelf) remove(name string) {
	os.Remove(filepath.Join(folder, name))
	delete(s.checked, name)
	s.report = true
}

// Drop what nobody used for two weeks, also while the server is out of reach.
func (s *shelf) expire(now time.Time) {
	found, _ := shelved()
	for i, info := range found {
		limit := unusedAfter
		if strings.HasSuffix(info.Name(), ".part") {
			limit = partialAfter
		}
		if now.Sub(info.ModTime()) > limit || i < len(found)-maxKept {
			s.remove(info.Name())
		}
	}
}

func (s *shelf) makeRoom(c config, wanted []stored) bool {
	var lacking int64
	names := map[string]bool{}
	for _, f := range wanted {
		names[f.SHA256], names[f.SHA256+".part"] = true, true
		if info, err := os.Stat(filepath.Join(folder, f.SHA256)); err == nil {
			lacking -= info.Size()
		} else if info, err := os.Stat(filepath.Join(folder, f.SHA256+".part")); err == nil {
			lacking -= info.Size()
		}
		lacking += f.Size
	}
	found, used := shelved()
	for _, info := range found {
		if used+lacking <= c.room() && lacking <= spare() {
			return true
		}
		if !names[info.Name()] {
			s.remove(info.Name())
			used -= info.Size()
		}
	}
	return used+lacking <= c.room() && lacking <= spare()
}

func (s *shelf) holds(f stored) bool {
	path := filepath.Join(folder, f.SHA256)
	info, err := os.Lstat(path)
	if err != nil {
		return false
	}
	if !info.Mode().IsRegular() || info.Size() != f.Size {
		s.remove(f.SHA256)
		return false
	}
	// Read the file again if anything touched it, and once after each start.
	if at, ok := s.checked[f.SHA256]; !ok || !at.Equal(info.ModTime()) {
		file, err := os.Open(path)
		if err != nil {
			return false
		}
		defer file.Close()
		digest := sha256.New()
		if _, err = io.Copy(digest, file); err != nil || hex.EncodeToString(digest.Sum(nil)) != f.SHA256 {
			s.remove(f.SHA256)
			return false
		}
	}
	return s.used(f.SHA256) == nil
}

func (s *shelf) used(name string) error {
	path := filepath.Join(folder, name)
	now := time.Now()
	if err := os.Chtimes(path, now, now); err != nil {
		return err
	}
	info, err := os.Stat(path)
	if err == nil {
		s.checked[name] = info.ModTime()
	}
	return err
}

func (c config) request(method, path, install string, body []byte) (*http.Request, error) {
	req, err := http.NewRequest(method, c.Server+path, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+c.Token)
	req.Header.Set("X-Solvio-Installation", install)
	req.Header.Set("X-Solvio-Image", c.Image)
	return req, nil
}

func (s *shelf) part(c config, install string, f stored, start int64, file io.Writer) (int64, error) {
	req, err := c.request("GET", "/api/worker/file", install, nil)
	if err != nil {
		return 0, err
	}
	req.Header.Set("X-Solvio-File", f.SHA256)
	req.Header.Set("X-Solvio-Offset", fmt.Sprint(start))
	sender := *client
	sender.Timeout = 5 * time.Minute
	res, err := sender.Do(req)
	if err != nil {
		return 0, err
	}
	defer res.Body.Close()
	switch {
	case res.StatusCode == 409 || res.StatusCode == 410:
		return 0, errStopped
	case res.StatusCode == 500 || res.StatusCode == 503:
		return 0, errUnavailable
	case res.StatusCode != 200:
		return 0, fmt.Errorf("file HTTP %d", res.StatusCode)
	}
	want := min(filePart, f.Size-start)
	n, err := io.Copy(file, io.LimitReader(res.Body, want))
	if err == nil && n != want {
		err = errors.New("incomplete file part")
	}
	return n, err
}

// Fetch one file from where an earlier attempt stopped. It gets its name only
// after the whole of it matches its checksum.
func (s *shelf) fetch(c config, install string, f stored) (bool, error) {
	path := filepath.Join(folder, f.SHA256)
	file, err := os.OpenFile(path+".part", os.O_RDWR|os.O_CREATE, 0600)
	if err != nil {
		return false, err
	}
	defer file.Close()
	var digest hash.Hash = sha256.New()
	at, err := io.Copy(digest, file)
	if err != nil {
		return false, err
	}
	for at < f.Size {
		n, err := s.part(c, install, f, at, io.MultiWriter(file, digest))
		at += n
		if err != nil {
			if n > 0 {
				s.failures = 0
			}
			return false, err
		}
		s.failures = 0
	}
	if at != f.Size || hex.EncodeToString(digest.Sum(nil)) != f.SHA256 {
		s.remove(f.SHA256 + ".part")
		return false, nil
	}
	if err = file.Sync(); err == nil {
		err = file.Chmod(0444)
	}
	if err == nil {
		err = os.Rename(path+".part", path)
	}
	if err != nil {
		return false, err
	}
	s.report = true
	return true, s.used(f.SHA256)
}

// Get everything that a job reads. The first result says why it can't be done.
func (s *shelf) collect(c config, install, key string, list []byte) (string, error) {
	var wanted []stored
	if !job.MatchString(key) || json.Unmarshal(list, &wanted) != nil || len(wanted) == 0 || len(wanted) > 20 {
		return "", errors.New("invalid list of files")
	}
	var total int64
	names := []string{}
	for _, f := range wanted {
		if !sha.MatchString(f.SHA256) || f.Size <= 0 || f.Size > 1<<40 || slices.Contains(names, f.SHA256) {
			return "", errors.New("invalid list of files")
		}
		names = append(names, f.SHA256)
		total += f.Size
	}
	if err := os.MkdirAll(folder, 0700); err != nil {
		return "", err
	}
	var lacking []stored
	for _, f := range wanted {
		if !s.holds(f) {
			lacking = append(lacking, f)
		}
	}
	if len(lacking) > 0 && (total > c.space() || !s.makeRoom(c, wanted)) {
		return "space", nil
	}
	for _, f := range lacking {
		log.Printf("fetching a file of %d MB", f.Size/1_000_000)
		done, err := s.fetch(c, install, f)
		if err == nil && !done {
			// The copy here may be at fault. Only a second mismatch is about the stored file.
			done, err = s.fetch(c, install, f)
		}
		if errors.Is(err, errUnavailable) {
			if s.failures++; s.failures >= 8 {
				s.failures = 0
				return "unavailable", nil
			}
		}
		if errors.Is(err, syscall.ENOSPC) {
			s.remove(f.SHA256 + ".part")
			return "space", nil
		}
		if err != nil {
			return "", err
		}
		if !done {
			return "damaged", nil
		}
	}
	s.job, s.files = key, names
	return "", nil
}

// Tell the server what is here, and drop what it no longer stores.
func (s *shelf) sync(c config, install string) error {
	names := []string{}
	found, _ := shelved()
	for _, info := range found {
		names = append(names, strings.TrimSuffix(info.Name(), ".part"))
	}
	slices.Sort(names)
	body, err := json.Marshal(map[string][]string{"files": slices.Compact(names)})
	if err != nil {
		return err
	}
	req, err := c.request("POST", "/api/worker/files", install, body)
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	res, err := client.Do(req)
	if err != nil {
		return err
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return fmt.Errorf("files HTTP %d", res.StatusCode)
	}
	var answer struct{ Remove []string }
	if err = json.NewDecoder(io.LimitReader(res.Body, 1_000_000)).Decode(&answer); err != nil {
		return err
	}
	for _, name := range answer.Remove {
		if sha.MatchString(name) {
			s.remove(name)
			s.remove(name + ".part")
		}
	}
	if len(answer.Remove) > 0 {
		log.Printf("removed %d deleted files", len(answer.Remove))
	}
	s.report = false
	return nil
}

// Between two contacts: drop old files, and report when something changed or once an hour.
func (s *shelf) tend(c config, install string) {
	now := time.Now()
	if c.Code == nil || !s.report && now.Before(s.next) {
		return
	}
	if now.After(s.next) {
		s.expire(now)
		s.next = now.Add(time.Hour)
	}
	if err := s.sync(c, install); err != nil {
		log.Printf("file list: %v", err)
		s.report = false
		s.next = now.Add(time.Minute)
	}
}
