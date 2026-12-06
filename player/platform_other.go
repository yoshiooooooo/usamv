//go:build !windows

// Non-Windows build: used only to test the supervisor on Linux against the real
// server (USAMV_MPV, USAMV_MPV_EXTRA, USAMV_HOME select the test environment).
package main

import (
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

func defaultDataDir() string {
	h, _ := os.UserHomeDir()
	return filepath.Join(h, ".usamv")
}

func mpvPath() string {
	if p := os.Getenv("USAMV_MPV"); p != "" {
		return p
	}
	return "mpv"
}

func ipcPath() string { return fmt.Sprintf("/tmp/usamv-mpv-%d.sock", os.Getpid()) }

func cleanupIPC(p string) { _ = os.Remove(p) }

func dialIPC(p string) (net.Conn, error) { return net.DialTimeout("unix", p, 2*time.Second) }

func extraMpvArgs() []string { return strings.Fields(os.Getenv("USAMV_MPV_EXTRA")) }

func hideWindow(cmd *exec.Cmd) {}

func prepareChild(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{Pdeathsig: syscall.SIGKILL}
}

func attachChild(cmd *exec.Cmd) {}

func keepAwake() { select {} }

func singleInstance(name string) (func(), bool) {
	_ = os.MkdirAll(dataDir(), 0o755)
	f, err := os.OpenFile(filepath.Join(dataDir(), name+".lock"), os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return func() {}, true
	}
	if syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB) != nil {
		f.Close()
		return func() {}, false
	}
	return func() { f.Close() }, true
}

func stopOthers() {}

func diagnoseImports(exe string) string { return "" }

func machineID() string {
	b, _ := os.ReadFile("/etc/machine-id")
	return strings.TrimSpace(string(b))
}

func osVersion() string { return "linux-test" }

func protect(b []byte) ([]byte, error)   { return b, nil }
func unprotect(b []byte) ([]byte, error) { return b, nil }
