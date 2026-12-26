package main

import (
	"bytes"
	"fmt"
	"net/http"
	"os"
	"strings"
	"testing"
)

func TestResumeAndValidateInput(t *testing.T) {
	dir, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	if err = os.Chdir(t.TempDir()); err != nil {
		t.Fatal(err)
	}
	defer os.Chdir(dir)
	key := strings.Repeat("a", 32)
	first := bytes.Repeat([]byte("x"), partSize)
	tail := []byte("remaining data")
	all := append(bytes.Clone(first), tail...)
	part := func(start int, b []byte) http.Header {
		h := make(http.Header)
		h.Set("X-Solvio-Key", key)
		h.Set("X-Solvio-Checksum", strings.Repeat("b", 64))
		h.Set("X-Solvio-Offset", fmt.Sprint(start))
		h.Set("X-Solvio-Total", fmt.Sprint(len(all)))
		h.Set("X-Solvio-Packed", sum(all))
		h.Set("X-Solvio-Part", sum(b))
		return h
	}
	if got, err := receive(part(0, first), first); err != nil || got != nil {
		t.Fatal("incomplete transfer submitted", err)
	}
	// Restart with no in-memory state.
	h := make(http.Header)
	if err = resume(h); err != nil || h.Get("X-Solvio-Resume") != fmt.Sprintf("%s:%d:%s", key, partSize, sum(first)) {
		t.Fatal("wrong resume position", err)
	}
	for field, bad := range map[string]string{"Key": strings.Repeat("c", 32), "Offset": "1", "Part": sum(nil), "Total": fmt.Sprint(maxPacked + 1)} {
		headers := part(partSize, tail)
		headers.Set("X-Solvio-"+field, bad)
		if _, err = receive(headers, tail); err == nil {
			t.Fatal("accepted invalid " + field)
		}
	}
	if got, err := receive(part(partSize, tail), tail); err != nil || !bytes.Equal(got, all) {
		t.Fatal("failed to resume", err)
	}
	// A restart after the final write still needs a verified submission.
	if got, err := receive(part(len(all), nil), nil); err != nil || !bytes.Equal(got, all) {
		t.Fatal("failed to resume completed input", err)
	}
	bad := part(len(all), nil)
	bad.Set("X-Solvio-Packed", sum(first))
	if _, err = receive(bad, nil); err == nil {
		t.Fatal("accepted inconsistent whole-file digest")
	}
	if _, err = os.Stat(incoming); !os.IsNotExist(err) {
		t.Fatal("retained damaged transfer")
	}
}
