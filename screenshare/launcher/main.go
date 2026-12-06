// USAMV-ScreenShare.exe – starts the "Partajează ecranul" app at Windows log-on and keeps it
// running: restarts it after a crash, never after the professor chose "Închide aplicația"
// (exit code 10). Starting the app never starts screen sharing.
// A second launch (desktop shortcut) just asks the running app to open its panel.
package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"time"
)

const exitUserQuit = 10

func logf(format string, a ...any) {
	dir := filepath.Join(os.Getenv("APPDATA"), "USAMV ScreenShare", "logs")
	_ = os.MkdirAll(dir, 0o755)
	p := filepath.Join(dir, "launcher.log")
	if st, err := os.Stat(p); err == nil && st.Size() > 512*1024 {
		_ = os.Rename(p, p+".1")
	}
	f, err := os.OpenFile(p, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644)
	if err != nil {
		return
	}
	defer f.Close()
	fmt.Fprintf(f, "%s %s\n", time.Now().Format("2006-01-02 15:04:05"), fmt.Sprintf(format, a...))
}

func main() {
	self, _ := os.Executable()
	app := filepath.Join(filepath.Dir(self), "app", "USAMV-ScreenShare-App.exe")
	if !singleInstance("Local\\USAMVScreenShareLauncher") {
		// already running: the app's own single-instance lock forwards this to the panel
		cmd := exec.Command(app)
		hide(cmd)
		_ = cmd.Start()
		return
	}
	logf("launcher started (%s)", app)
	backoff := 2 * time.Second
	for {
		start := time.Now()
		cmd := exec.Command(app)
		hide(cmd)
		err := cmd.Run()
		code := 0
		if err != nil {
			if ee, ok := err.(*exec.ExitError); ok {
				code = ee.ExitCode()
			} else {
				code = -1
			}
		}
		if code == exitUserQuit || code == 0 {
			logf("app exited with %d: not restarting", code)
			return
		}
		if time.Since(start) > 2*time.Minute {
			backoff = 2 * time.Second
		}
		logf("app exited unexpectedly (%d, %v): restarting in %s", code, err, backoff)
		time.Sleep(backoff)
		if backoff < 30*time.Second {
			backoff *= 2
		}
	}
}
