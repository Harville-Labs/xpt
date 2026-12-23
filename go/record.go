package xpt

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sync"
)

// runDirectory is the run `xpt test` created, "" when the tests run without it. It is read
// during each test because Go ignores what a package reads as it loads when it decides
// whether a cached result still holds.
func runDirectory() string { return os.Getenv("XPT_RUN_DIR") }

var writing sync.Mutex

type observation struct {
	Status   string
	Detail   string
	Expected json.RawMessage
	Actual   json.RawMessage
}

type recordedSite struct {
	Kind     string  `json:"kind"`
	Path     string  `json:"path"`
	Line     int     `json:"line"`
	Source   string  `json:"source"`
	File     string  `json:"file,omitempty"`
	FileCopy *string `json:"file_copy,omitempty"`
}

type recordedLine struct {
	SchemaVersion int             `json:"schema_version"`
	Run           string          `json:"run"`
	Test          string          `json:"test"`
	Site          recordedSite    `json:"site"`
	Status        string          `json:"status"`
	Detail        string          `json:"detail"`
	Expected      json.RawMessage `json:"expected,omitempty"`
	Actual        json.RawMessage `json:"actual,omitempty"`
}

// siteState is what one call site has done so far. A call that passes for one case and fails
// for another has no value that suits both, and the run shows that only if it holds the pass.
type siteState struct {
	passed json.RawMessage
	test   string
	failed bool
}

type siteKey struct {
	path string
	line int
	file string
}

var sites = map[siteKey]*siteState{}

func stateOf(at position) *siteState {
	key := siteKey{at.path, at.line, at.file}
	if sites[key] == nil {
		sites[key] = &siteState{}
	}
	return sites[key]
}

// pass notes a call whose value was as expected.
func pass(test string, at position, expected json.RawMessage) error {
	if runDirectory() == "" {
		return nil
	}
	writing.Lock()
	defer writing.Unlock()
	state := stateOf(at)
	known := state.passed != nil
	state.passed, state.test = expected, test
	if !state.failed || known {
		return nil
	}
	return write(test, at, observation{Status: "passed", Expected: expected, Actual: expected})
}

// record adds a failed call to the run, and reports whether there is one.
func record(test string, at position, seen observation) (bool, error) {
	if runDirectory() == "" {
		return false, nil
	}
	writing.Lock()
	defer writing.Unlock()
	state := stateOf(at)
	if state.passed != nil && !state.failed {
		before := observation{Status: "passed", Expected: state.passed, Actual: state.passed}
		if err := write(state.test, at, before); err != nil {
			return false, err
		}
	}
	state.failed = true
	return true, write(test, at, seen)
}

func write(test string, at position, seen observation) error {
	source, err := saveCopy(at.path)
	if err != nil {
		return err
	}
	site := recordedSite{Kind: "position", Path: at.path, Line: at.line, Source: source}
	if at.file != "" {
		copied := ""
		if at.fileExists {
			if copied, err = saveCopy(at.file); err != nil {
				return err
			}
		}
		site.File, site.FileCopy = at.file, &copied
	}
	line, err := json.Marshal(recordedLine{
		SchemaVersion: 1,
		Run:           filepath.Base(runDirectory()),
		Test:          at.pkg + "." + test,
		Site:          site,
		Status:        seen.Status,
		Detail:        seen.Detail,
		Expected:      seen.Expected,
		Actual:        seen.Actual,
	})
	if err != nil {
		return err
	}
	name := filepath.Join(runDirectory(), fmt.Sprintf("go-%d.jsonl", os.Getpid()))
	out, err := os.OpenFile(name, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
	if err != nil {
		return err
	}
	if _, err := out.Write(append(line, '\n')); err != nil {
		out.Close()
		return err
	}
	return out.Close()
}

// saveCopy keeps a copy of a file as it was during the run, named by its digest.
func saveCopy(path string) (string, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return "", err
	}
	sum := sha256.Sum256(data)
	name := hex.EncodeToString(sum[:])
	copied := filepath.Join(runDirectory(), "sources", name)
	if _, err := os.Stat(copied); err == nil {
		return name, nil
	}
	if err := os.MkdirAll(filepath.Dir(copied), 0o755); err != nil {
		return "", err
	}
	return name, os.WriteFile(copied, data, 0o644)
}
