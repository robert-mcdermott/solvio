package main

import (
	"crypto/sha256"
	"errors"
	"fmt"
	"net/http"
	"os"
	"strconv"
)

const partSize = 256 * 1024
const maxPacked = 14_100_000

// The process holds the exclusive state-directory lock. A single slot needs
// only one persistent partial file, prefixed with its fixed length job ID.
const incoming = "input.partial"

func sum(data []byte) string { return fmt.Sprintf("%x", sha256.Sum256(data)) }

func prefix() (string, []byte, error) {
	info, err := os.Stat(incoming)
	if os.IsNotExist(err) {
		return "", nil, nil
	}
	if err != nil {
		return "", nil, err
	}
	if !info.Mode().IsRegular() || info.Mode().Perm()&0077 != 0 || info.Size() > maxPacked+32 {
		return "", nil, errors.New("invalid transfer file")
	}
	b, err := os.ReadFile(incoming)
	if err != nil {
		return "", nil, err
	}
	if len(b) < 32 || !job.Match(b[:32]) {
		return "", nil, nil
	}
	return string(b[:32]), b[32:], nil
}

func resume(h http.Header) error {
	key, data, err := prefix()
	if err != nil {
		return err
	}
	if key != "" {
		h.Set("X-Solvio-Resume", fmt.Sprintf("%s:%d:%s", key, len(data), sum(data)))
	}
	return nil
}

// The coordinator verifies the digest of the saved prefix before sending
// another part. The driver independently checks the expanded request.
func receive(h http.Header, data []byte) ([]byte, error) {
	key, packed := h.Get("X-Solvio-Key"), h.Get("X-Solvio-Packed")
	start, e := strconv.Atoi(h.Get("X-Solvio-Offset"))
	total, f := strconv.Atoi(h.Get("X-Solvio-Total"))
	if e != nil || f != nil || !job.MatchString(key) || !sha.MatchString(packed) ||
		!sha.MatchString(h.Get("X-Solvio-Checksum")) ||
		total <= 0 || total > maxPacked || start < 0 || start > total ||
		len(data) != min(partSize, total-start) || sum(data) != h.Get("X-Solvio-Part") {
		return nil, errors.New("invalid input fragment")
	}
	flags := os.O_WRONLY | os.O_APPEND
	if start == 0 {
		flags = os.O_WRONLY | os.O_CREATE | os.O_TRUNC
	} else {
		saved, prior, err := prefix()
		if err != nil || saved != key || len(prior) != start {
			return nil, errors.New("unmatched input prefix")
		}
	}
	file, err := os.OpenFile(incoming, flags, 0600)
	if err != nil {
		return nil, err
	}
	if start == 0 {
		_, err = file.WriteString(key)
	}
	if err == nil {
		_, err = file.Write(data)
	}
	if err == nil {
		err = file.Sync()
	}
	if closeErr := file.Close(); err == nil {
		err = closeErr
	}
	if err != nil {
		return nil, err
	}
	if start+len(data) < total {
		return nil, nil
	}
	saved, b, err := prefix()
	if err != nil || saved != key || len(b) != total || sum(b) != packed {
		os.Remove(incoming)
		return nil, errors.New("transfer checksum mismatch")
	}
	return b, nil
}
