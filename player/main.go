// USAMV Player – lightweight signage player for the 14 mini PCs.
//
// Process layout (no admin rights needed at runtime):
//
//	usamv-player.exe            watchdog: single instance, restarts the supervisor after a crash,
//	                            exits for good when the user chose "Close stream".
//	usamv-player.exe --run      supervisor: enrollment, heartbeat, mpv control, recovery.
//	  └─ mpv.exe                decoder/renderer (hardware decoding), killed with its parent (job object).
//
// All connections are outgoing HTTPS to the server; nothing listens on the network.
package main

import (
	"flag"
	"fmt"
	"os"
	"os/exec"
	"time"
)

const (
	Version        = "1.0.0"
	ExitUserClosed = 10 // "Close stream" chosen: do not restart until next login / manual launch
	ExitStop       = 0
)

func main() {
	run := flag.Bool("run", false, "run the supervisor (normally started by the watchdog)")
	stop := flag.Bool("stop", false, "stop a running player (used by the uninstaller)")
	ver := flag.Bool("version", false, "print version")
	flag.Parse()
	if *ver {
		fmt.Println("USAMV Player", Version)
		return
	}
	if *stop {
		stopOthers()
		return
	}
	if *run {
		os.Exit(runSupervisor())
	}
	os.Exit(runWatchdog())
}

// runWatchdog keeps exactly one supervisor alive.
func runWatchdog() int {
	release, ok := singleInstance("USAMVPlayerWatchdog")
	if !ok {
		return 0 // already running (e.g. shortcut clicked twice)
	}
	defer release()
	logf := openLog("watchdog")
	self, _ := os.Executable()
	backoff := 2 * time.Second
	for {
		start := time.Now()
		cmd := exec.Command(self, "--run")
		hideWindow(cmd)
		err := cmd.Run()
		code := 0
		if err != nil {
			if ee, ok := err.(*exec.ExitError); ok {
				code = ee.ExitCode()
			} else {
				code = -1
			}
		}
		if code == ExitUserClosed || code == ExitStop {
			logf("supervisor exited with %d: stopping", code)
			return 0
		}
		if time.Since(start) > 2*time.Minute {
			backoff = 2 * time.Second
		}
		logf("supervisor exited unexpectedly (%d, %v); restarting in %s", code, err, backoff)
		time.Sleep(backoff)
		if backoff < 30*time.Second {
			backoff *= 2
		}
	}
}
