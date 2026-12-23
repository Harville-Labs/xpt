// Package xpt compares values in tests and records the ones that differ, so that
// `xpt accept` can write the actual value into the test source as a Go literal.
package xpt

import (
	"bytes"
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"strings"
	"testing"
)

const review = "Run `xpt test` to review it and accept it."

// Expect fails the test unless got equals want. Values are equal when their types and every
// element are, and a nil slice or map differs from an empty one.
//
// Leaving out want always fails, so a new expectation never passes unreviewed. The test runs
// on after a failure, and `xpt accept` writes got in as the third argument.
func Expect[T any](t testing.TB, got T, want ...T) {
	t.Helper()
	at := caller()
	if len(want) > 1 {
		t.Fatalf("xpt.Expect takes one expected value, got %d.", len(want))
	}
	actual, err := encode(got, at.pkg)
	if err != nil {
		unsupported(t, at, err)
		return
	}
	if len(want) == 0 {
		fail(t, at, observation{Status: "missing", Actual: actual}, got, nil)
		return
	}
	expected, err := encode(want[0], at.pkg)
	if err != nil {
		unsupported(t, at, err)
		return
	}
	if bytes.Equal(actual, expected) {
		passed(t, at, expected)
		return
	}
	fail(t, at, observation{Status: "mismatch", Expected: expected, Actual: actual}, got, want[0])
}

// ExpectFile is Expect with the expected value kept in the file at path, beside the test
// file. A .json file holds any value xpt can record. Any other file holds a string or []byte.
func ExpectFile[T any](t testing.TB, got T, path string) {
	t.Helper()
	at := caller()
	name := filepath.Join(filepath.Dir(at.path), filepath.FromSlash(path))
	stored, err := os.ReadFile(name)
	missing := errors.Is(err, fs.ErrNotExist)
	if err != nil && !missing {
		t.Fatalf("xpt cannot read %s: %v", path, err)
	}
	actual, err := encode(got, at.pkg)
	if err != nil {
		unsupported(t, at, err)
		return
	}
	at.file, at.fileExists = name, !missing
	seen := observation{Status: "missing", Actual: actual}
	if !strings.HasSuffix(path, ".json") {
		text, ok := plainText(got)
		if !ok {
			t.Fatalf("%s holds text. Name the file .json to keep any other value.", path)
		}
		seen.Actual = quoted(text)
		if !missing {
			seen.Expected = quoted(string(stored))
		}
	} else if !missing {
		if seen.Expected, err = compact(stored); err != nil {
			t.Fatalf("%s is not JSON: %v. Delete it and accept the value again.", path, err)
		}
	}
	if !missing {
		if same(seen.Actual, seen.Expected) {
			passed(t, at, seen.Expected)
			return
		}
		seen.Status = "mismatch"
	}
	fail(t, at, seen, got, string(stored))
}

// Ptr returns a pointer to v. `xpt accept` writes it for a pointer to a number or a string.
func Ptr[T any](v T) *T { return &v }

// As returns v as a T. `xpt accept` writes it for a named type inside an interface, where a
// plain number or string would have another type.
func As[T any](v T) T { return v }

func plainText(value any) (string, bool) {
	switch v := value.(type) {
	case string:
		return v, true
	case []byte:
		return string(v), true
	}
	return "", false
}

func compact(data []byte) (json.RawMessage, error) {
	var out bytes.Buffer
	err := json.Compact(&out, data)
	return out.Bytes(), err
}

// same compares two recorded values, whatever their key order and the format of each float.
func same(a, b json.RawMessage) bool {
	x, errX := parsed(a)
	y, errY := parsed(b)
	return errX == nil && errY == nil && reflect.DeepEqual(x, y)
}

func parsed(data json.RawMessage) (any, error) {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.UseNumber()
	var value any
	err := decoder.Decode(&value)
	return normalized(value), err
}

func normalized(value any) any {
	switch v := value.(type) {
	case json.Number:
		if f, err := v.Float64(); err == nil && strings.ContainsAny(v.String(), ".eE") {
			return f
		}
	case []any:
		for i := range v {
			v[i] = normalized(v[i])
		}
	case map[string]any:
		for k := range v {
			v[k] = normalized(v[k])
		}
	}
	return value
}

func unsupported(t testing.TB, at position, err error) {
	t.Helper()
	if !recorded(t, at, observation{Status: "unsupported", Detail: err.Error()}) {
		t.Error(err)
	}
}

func passed(t testing.TB, at position, expected json.RawMessage) {
	t.Helper()
	if err := pass(t.Name(), at, expected); err != nil {
		t.Errorf("xpt could not record this call: %v", err)
	}
}

// recorded reports whether `xpt test` has the failure and will fail for it.
func recorded(t testing.TB, at position, seen observation) bool {
	t.Helper()
	ok, err := record(t.Name(), at, seen)
	if err != nil {
		t.Errorf("xpt could not record this failure: %v", err)
	}
	return ok
}

func fail(t testing.TB, at position, seen observation, got, want any) {
	t.Helper()
	if recorded(t, at, seen) {
		return
	}
	if seen.Status == "missing" {
		t.Errorf("xpt.Expect has no expected value. Got: %+v. %s", got, review)
		return
	}
	t.Errorf("xpt.Expect mismatch. %s\n got: %+v\nwant: %+v", review, got, want)
}

type position struct {
	path       string
	line       int
	pkg        string
	file       string
	fileExists bool
}

// caller is the position of the test's call, two frames up from here.
func caller() position {
	pc, path, line, ok := runtime.Caller(2)
	if !ok {
		panic("xpt: the Go runtime has no caller for this call")
	}
	return position{path: path, line: line, pkg: packageOf(runtime.FuncForPC(pc).Name())}
}

// packageOf returns the import path in a function name such as
// "example.com/shop.(*Cart).Total.func1".
func packageOf(function string) string {
	slash := strings.LastIndexByte(function, '/') + 1
	name, _, _ := strings.Cut(function[slash:], ".")
	return strings.ReplaceAll(function[:slash]+name, "%2e", ".")
}
