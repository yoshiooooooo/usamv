package main

import (
	"bufio"
	"bytes"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// ============================================================ mpv JSON IPC
type mpvIPC struct {
	conn    net.Conn
	mu      sync.Mutex
	next    int64
	pending map[int64]chan map[string]any
	events  chan map[string]any
	closed  chan struct{}
}

func newIPC(c net.Conn) *mpvIPC {
	m := &mpvIPC{conn: c, pending: map[int64]chan map[string]any{}, events: make(chan map[string]any, 64), closed: make(chan struct{})}
	go m.read()
	return m
}

func (m *mpvIPC) read() {
	defer close(m.closed)
	r := bufio.NewReaderSize(m.conn, 64*1024)
	for {
		line, err := r.ReadBytes('\n')
		if err != nil {
			return
		}
		var msg map[string]any
		if json.Unmarshal(line, &msg) != nil {
			continue
		}
		if id, ok := msg["request_id"].(float64); ok {
			m.mu.Lock()
			ch := m.pending[int64(id)]
			delete(m.pending, int64(id))
			m.mu.Unlock()
			if ch != nil {
				ch <- msg
			}
			continue
		}
		if _, ok := msg["event"]; ok {
			select {
			case m.events <- msg:
			default: // never block mpv
			}
		}
	}
}

func (m *mpvIPC) cmd(args ...any) (any, error) {
	id := atomic.AddInt64(&m.next, 1)
	ch := make(chan map[string]any, 1)
	m.mu.Lock()
	m.pending[id] = ch
	m.mu.Unlock()
	b, _ := json.Marshal(map[string]any{"command": args, "request_id": id})
	_ = m.conn.SetWriteDeadline(time.Now().Add(3 * time.Second))
	if _, err := m.conn.Write(append(b, '\n')); err != nil {
		return nil, err
	}
	select {
	case resp := <-ch:
		if e, _ := resp["error"].(string); e != "success" {
			return nil, errors.New(e)
		}
		return resp["data"], nil
	case <-time.After(4 * time.Second):
		m.mu.Lock()
		delete(m.pending, id)
		m.mu.Unlock()
		return nil, errors.New("ipc timeout")
	case <-m.closed:
		return nil, errors.New("ipc closed")
	}
}

func (m *mpvIPC) get(p string) any         { v, _ := m.cmd("get_property", p); return v }
func (m *mpvIPC) set(p string, v any) error { _, err := m.cmd("set_property", p, v); return err }
func num(v any) float64                    { f, _ := v.(float64); return f }
func truthy(v any) bool                    { b, _ := v.(bool); return b }

// ============================================================ supervisor
const inputConf = `# USAMV Player: only these inputs exist; everything else is ignored.
MBTN_RIGHT script-message usamv-menu
MBTN_LEFT  script-message usamv-click
CLOSE_WIN  script-message usamv-close
`

type sup struct {
	log    func(string, ...any)
	cfg    *Config
	mu     sync.Mutex
	token  string
	http   *http.Client
	ipc    *mpvIPC
	mpv    *exec.Cmd
	mpvEnd chan error

	state, lastErr      string
	restarts, reconnect int
	started             time.Time
	loaded              bool
	loadAt, lastMove    time.Time
	lastPos             float64
	failures            int
	nextLoad            time.Time
	enrollCode          string
	quitting            bool
	menuOpen            bool
	menuRect            [4]float64
	menuAt              time.Time
	health              map[string]any
	mpvVersion          string

	// what the server wants on screen (long poll /api/device/play): playlist HLS or a live share
	target     playTarget
	playing    playTarget // what was last loaded into mpv
	targetCh   chan struct{}
	shareSpeed float64
}

type playTarget struct {
	Key, Mode, URL, Session string
}

// mpv settings per source: the playlist is pre-rendered HLS (large buffer, smooth),
// a live share is MPEG-TS straight from a professor's laptop (smallest possible delay).
var playlistProps = map[string]any{
	"cache": "yes", "cache-pause": "yes", "demuxer-max-bytes": "64MiB", "demuxer-readahead-secs": 20,
	"demuxer-lavf-o": "live_start_index=-3,seg_max_retry=10,max_reload=1000,m3u8_hold_counters=1000,http_persistent=1,rw_timeout=15000000",
	"speed": 1.0,
}
var shareProps = map[string]any{
	"cache": "no", "cache-pause": "no", "demuxer-max-bytes": "8MiB", "demuxer-readahead-secs": 0,
	"demuxer-lavf-o": "fflags=+nobuffer,probesize=300000,analyzeduration=800000,rw_timeout=6000000",
	"speed": 1.0,
}

func runSupervisor() int {
	s := &sup{log: openLog("player"), started: time.Now(), state: "starting",
		http: &http.Client{Timeout: 15 * time.Second}, targetCh: make(chan struct{}, 1)}
	s.log("USAMV Player %s starting (%s/%s)", Version, runtime.GOOS, runtime.GOARCH)
	go keepAwake()
	for {
		cfg, err := loadConfig()
		if err == nil {
			s.cfg = cfg
			break
		}
		s.log("config error: %v", err)
		time.Sleep(30 * time.Second)
	}
	s.token = s.cfg.Token()
	go s.enrollLoop()
	go s.heartbeatLoop()
	go s.controlLoop()
	return s.mainLoop()
}

func (s *sup) getToken() string { s.mu.Lock(); defer s.mu.Unlock(); return s.token }

func (s *sup) pcLabel() string {
	return "PC " + strings.TrimPrefix(strings.ToUpper(s.cfg.DeviceID), "PC")
}

// ---------------------------------------------------------------- mpv process
func (s *sup) startMpv() error {
	dir := dataDir()
	_ = os.MkdirAll(dir, 0o755)
	ic := filepath.Join(dir, "input.conf")
	_ = os.WriteFile(ic, []byte(inputConf), 0o644)
	pipe := ipcPath()
	cleanupIPC(pipe)
	args := []string{
		"--idle=yes", "--force-window=yes", "--fullscreen", "--ontop", "--border=no",
		"--title=USAMV Player", "--config=no", "--load-scripts=no", "--ytdl=no", "--osc=no",
		"--osd-bar=no", "--osd-level=1", "--input-default-bindings=no", "--input-builtin-bindings=no",
		"--input-conf=" + ic, "--input-ipc-server=" + pipe, "--cursor-autohide=1000",
		"--window-dragging=no", "--stop-screensaver=yes", "--keep-open=no",
		"--hwdec=auto-safe", "--vo=gpu", "--video-sync=audio", "--audio-display=no",
		"--cache=yes", "--demuxer-max-bytes=64MiB", "--demuxer-max-back-bytes=8MiB", "--demuxer-readahead-secs=20",
		"--network-timeout=20", "--hls-bitrate=max",
		"--demuxer-lavf-o=live_start_index=-3,seg_max_retry=10,max_reload=1000,m3u8_hold_counters=1000,http_persistent=1,rw_timeout=15000000",
		"--msg-level=all=warn", "--terminal=no",
	}
	// mpv's own log (warnings only, rotated at every start) explains start-up failures
	logDir := filepath.Join(dir, "logs")
	_ = os.MkdirAll(logDir, 0o755)
	mpvLog := filepath.Join(logDir, "mpv.log")
	_ = os.Remove(mpvLog + ".1")
	_ = os.Rename(mpvLog, mpvLog+".1")
	args = append(args, "--log-file="+mpvLog)
	args = append(args, extraMpvArgs()...)
	cmd := exec.Command(mpvPath(), args...)
	prepareChild(cmd)
	started := time.Now()
	if err := cmd.Start(); err != nil {
		return fmt.Errorf("mpv could not be started: %w", err)
	}
	attachChild(cmd)
	end := make(chan error, 1)
	go func() { end <- cmd.Wait() }()
	// The first launches of a new mpv.exe can be held for a long time by antivirus
	// cloud scans ("block at first sight"), so wait generously and never kill early.
	var conn net.Conn
	var err error
	waitingLogged := false
	for {
		conn, err = dialIPC(pipe)
		if err == nil {
			break
		}
		select {
		case werr := <-end:
			diag := ""
			if time.Since(started) < 5*time.Second {
				diag = "; " + diagnoseImports(mpvPath())
			}
			return fmt.Errorf("mpv exited during start-up after %s (%v)%s; mpv log: %s",
				time.Since(started).Round(time.Second), werr, diag, logTail(mpvLog))
		default:
		}
		if !waitingLogged && time.Since(started) > 10*time.Second {
			waitingLogged = true
			s.mu.Lock()
			s.lastErr = "mpv is still starting (antivirus scan of mpv.exe?)"
			s.mu.Unlock()
			s.log("mpv has not opened its control pipe after 10 s; still waiting")
		}
		if time.Since(started) > 120*time.Second {
			_ = cmd.Process.Kill()
			<-end
			return fmt.Errorf("mpv did not start within 120 s; mpv log: %s", logTail(mpvLog))
		}
		time.Sleep(250 * time.Millisecond)
	}
	s.mpv, s.mpvEnd = cmd, end
	s.log("mpv control pipe ready after %s", time.Since(started).Round(100*time.Millisecond))
	s.ipc = newIPC(conn)
	_ = s.ipc.set("user-agent", "USAMV-Player/"+Version+" ("+s.cfg.DeviceID+")")
	if v, ok := s.ipc.get("mpv-version").(string); ok {
		s.mu.Lock()
		s.mpvVersion = v
		s.mu.Unlock()
	}
	s.loaded = false
	s.nextLoad = time.Now()
	s.log("mpv started (pid %d)", cmd.Process.Pid)
	return nil
}

// logTail returns the last lines of a log file on one line (for heartbeat errors).
func logTail(path string) string {
	b, err := os.ReadFile(path)
	if err != nil || len(b) == 0 {
		return "(empty)"
	}
	if len(b) > 700 {
		b = b[len(b)-700:]
	}
	return strings.Join(strings.Fields(strings.ReplaceAll(string(b), "\n", " | ")), " ")
}

func (s *sup) currentTarget() playTarget {
	s.mu.Lock()
	defer s.mu.Unlock()
	t := s.target
	if t.Mode != "share" || t.URL == "" {
		t = playTarget{Key: "playlist", Mode: "playlist", URL: s.cfg.Server + "/hls/" + s.cfg.DeviceID + "/live.m3u8"}
	}
	return t
}

func (s *sup) load() {
	tok := s.getToken()
	if tok == "" {
		return
	}
	t := s.currentTarget()
	props := playlistProps
	if t.Mode == "share" {
		props = shareProps
	}
	for k, v := range props {
		if err := s.ipc.set(k, v); err != nil {
			s.log("set %s: %v", k, err)
		}
	}
	s.shareSpeed = 1
	_ = s.ipc.set("http-header-fields", []string{"Authorization: Bearer " + tok})
	if _, err := s.ipc.cmd("loadfile", t.URL, "replace"); err != nil {
		s.log("loadfile: %v", err)
	}
	if t.Key != s.playing.Key {
		s.log("now playing: %s", t.Key)
	}
	s.playing = t
	s.loaded, s.loadAt, s.lastMove, s.lastPos = true, time.Now(), time.Now(), -1
	if s.state != "playing" {
		s.setState("connecting", "")
	}
}

func (s *sup) scheduleReload(reason string) {
	s.failures++
	d := time.Duration(1<<min(s.failures, 4)) * time.Second // 2,4,8,10,10… s
	if d > 10*time.Second {
		d = 10 * time.Second
	}
	s.reconnect++
	s.loaded = false
	// A reload that cannot unstick the demuxer (e.g. a hung TLS read) escalates
	// to restarting mpv itself; the main loop starts a fresh one.
	if s.failures >= 3 && time.Since(s.lastMove) > 60*time.Second && s.mpv != nil {
		s.log("no progress for %s after %d reloads: restarting mpv", time.Since(s.lastMove).Round(time.Second), s.failures)
		_ = s.mpv.Process.Kill()
	}
	s.nextLoad = time.Now().Add(d)
	s.setState("reconnecting", reason)
	s.log("reload in %s: %s", d, reason)
}

func (s *sup) setState(st, err string) {
	s.state = st
	if err != "" {
		s.lastErr = err
	}
	switch st {
	case "playing":
		s.overlay(2, "")
	case "enrolling":
		s.overlay(2, s.statusText(s.pcLabel(), "Așteaptă aprobarea în panoul de administrare.\\NCod: "+s.enrollCode))
	case "connecting", "reconnecting":
		s.overlay(2, s.statusText(s.pcLabel(), "Se conectează la server…"))
	}
}

func assEscape(t string) string {
	r := strings.NewReplacer("{", "(", "}", ")")
	return r.Replace(t)
}

func (s *sup) statusText(title, sub string) string {
	return `{\an5\pos(960,500)\fs54\bord0\shad0\b1\1c&HFFFFFF&}USAMV · ` + assEscape(title) +
		`\N{\b0\fs30\1c&HB8B8B8&}` + assEscape(sub)
}

func (s *sup) overlay(id int, data string) {
	if s.ipc == nil {
		return
	}
	if data == "" {
		// positional form: mpv 0.42 rejects the named-argument (map) form of osd-overlay
		if _, err := s.ipc.cmd("osd-overlay", id, "none", ""); err != nil {
			s.log("remove overlay %d: %v", id, err)
		}
		return
	}
	s.assOverlay(id, data, 1920, 1080)
}

// assOverlay draws ASS events in a fixed coordinate space. Parameter support
// differs between mpv releases, so fall back to simpler forms if rejected.
func (s *sup) assOverlay(id int, data string, rx, ry int) {
	tries := []any{
		[]any{"osd-overlay", id, "ass-events", data, rx, ry, id},
		[]any{"osd-overlay", fmt.Sprint(id), "ass-events", data, fmt.Sprint(rx), fmt.Sprint(ry), fmt.Sprint(id)},
		map[string]any{"name": "osd-overlay", "id": id, "format": "ass-events", "data": data, "res_x": rx, "res_y": ry, "z": id},
		map[string]any{"name": "osd-overlay", "id": id, "format": "ass-events", "data": data},
	}
	for i, c := range tries {
		var err error
		if arr, ok := c.([]any); ok {
			_, err = s.ipc.cmd(arr...)
		} else {
			_, err = s.ipc.cmd(c)
		}
		if err == nil {
			if i > 0 {
				s.log("osd-overlay accepted with fallback form %d", i)
			}
			return
		} else {
			b, _ := json.Marshal(c)
			s.log("osd-overlay form %d rejected (%v): %.300s", i, err, b)
		}
	}
}

// ---------------------------------------------------------------- right-click menu
func (s *sup) showMenu() {
	dims, _ := s.ipc.get("osd-dimensions").(map[string]any)
	mp, _ := s.ipc.get("mouse-pos").(map[string]any)
	w, h := num(dims["w"]), num(dims["h"])
	if w <= 0 || h <= 0 {
		w, h = 1920, 1080
	}
	sc := h / 1080
	bw, bh := 330*sc, 68*sc
	x, y := num(mp["x"]), num(mp["y"])
	if x+bw > w {
		x = w - bw - 4
	}
	if y+bh > h {
		y = h - bh - 4
	}
	s.menuRect = [4]float64{x, y, x + bw, y + bh}
	s.menuOpen, s.menuAt = true, time.Now()
	data := fmt.Sprintf(`{\an7\pos(%.0f,%.0f)\bord1\shad0\3c&H555555&\1c&H1E1E1E&\1a&H00&\p1}m 0 0 l %.0f 0 %.0f %.0f 0 %.0f{\p0}`+"\n"+
		`{\an4\pos(%.0f,%.0f)\fs%.0f\bord0\shad0\b1\1c&HFFFFFF&}✕   Close stream`,
		x, y, bw, bw, bh, bh, x+26*sc, y+bh/2, 30*sc)
	s.assOverlay(1, data, int(w), int(h))
	s.log("menu at %.0f,%.0f (osd %.0fx%.0f)", x, y, w, h)
	_ = s.ipc.set("cursor-autohide", "no")
}

func (s *sup) hideMenu() {
	s.menuOpen = false
	s.overlay(1, "")
	_ = s.ipc.set("cursor-autohide", "1000")
}

func (s *sup) click() bool {
	if !s.menuOpen {
		return false
	}
	mp, _ := s.ipc.get("mouse-pos").(map[string]any)
	x, y := num(mp["x"]), num(mp["y"])
	r := s.menuRect
	s.hideMenu()
	return x >= r[0] && x <= r[2] && y >= r[1] && y <= r[3]
}

// ---------------------------------------------------------------- main loop
func (s *sup) mainLoop() int {
	recent := []time.Time{}
	for {
		if s.mpv == nil {
			if err := s.startMpv(); err != nil {
				s.mpv, s.ipc = nil, nil
				s.log("cannot start mpv: %v", err)
				s.mu.Lock()
				s.lastErr = err.Error()
				s.mu.Unlock()
				time.Sleep(5 * time.Second)
				continue
			}
			if s.getToken() == "" {
				s.setState("enrolling", "")
			}
		}
		tick := time.NewTicker(time.Second)
		exitCode := -1
	loop:
		for {
			select {
			case err := <-s.mpvEnd:
				tick.Stop()
				if s.quitting {
					return ExitUserClosed
				}
				s.restarts++
				s.log("mpv exited unexpectedly: %v", err)
				s.lastErr = fmt.Sprintf("player restarted (%v)", err)
				s.mpv, s.ipc = nil, nil
				now := time.Now()
				recent = append(recent, now)
				for len(recent) > 0 && now.Sub(recent[0]) > 2*time.Minute {
					recent = recent[1:]
				}
				if len(recent) > 6 {
					return 3 // let the watchdog restart everything
				}
				time.Sleep(time.Second)
				break loop
			case ev := <-s.ipc.events:
				if code := s.onEvent(ev); code >= 0 {
					exitCode = code
				}
			case <-s.targetCh:
				// the server switched this TV (live share started/stopped): change at once
				if s.getToken() != "" && s.currentTarget().Key != s.playing.Key {
					s.failures = 0
					s.load()
				}
			case <-tick.C:
				s.onTick()
			}
			if exitCode >= 0 {
				return s.quit(exitCode)
			}
		}
	}
}

func (s *sup) quit(code int) int {
	s.quitting = true
	s.log("closing (user request)")
	_, _ = s.ipc.cmd("quit")
	select {
	case <-s.mpvEnd:
	case <-time.After(3 * time.Second):
		_ = s.mpv.Process.Kill()
	}
	return code
}

func (s *sup) onEvent(ev map[string]any) int {
	switch ev["event"] {
	case "client-message":
		args, _ := ev["args"].([]any)
		if len(args) == 0 {
			return -1
		}
		if args[0] != "usamv-click" {
			s.log("input: %v", args[0])
		}
		switch args[0] {
		case "usamv-menu":
			s.showMenu()
		case "usamv-click":
			if s.click() {
				return ExitUserClosed
			}
		case "usamv-close":
			return ExitUserClosed
		}
	case "end-file":
		if s.loaded && !s.quitting {
			reason, _ := ev["reason"].(string)
			msg, _ := ev["file_error"].(string)
			if reason == "stop" {
				return -1 // replaced by our own loadfile (source switch)
			}
			if s.playing.Mode == "share" {
				// a share ended or hiccupped: retry quickly, or go back to the playlist
				s.loaded = false
				s.nextLoad = time.Now().Add(time.Second)
				s.setState("reconnecting", "live share ended: "+reason+" "+msg)
				return -1
			}
			s.scheduleReload("stream ended: " + reason + " " + msg)
		}
	case "playback-restart":
		s.failures = 0
		s.setState("playing", "")
	}
	return -1
}

func (s *sup) onTick() {
	now := time.Now()
	if s.menuOpen && now.Sub(s.menuAt) > 8*time.Second {
		s.hideMenu()
	}
	if s.getToken() == "" {
		if s.state != "enrolling" {
			s.setState("enrolling", "")
		}
		if s.loaded {
			_, _ = s.ipc.cmd("stop")
			s.loaded = false
		}
		return
	}
	if !s.loaded {
		if now.After(s.nextLoad) {
			s.load()
		}
		return
	}
	if now.Second()%2 != 0 {
		return
	}
	idle := truthy(s.ipc.get("idle-active"))
	pos := num(s.ipc.get("time-pos"))
	if pos != s.lastPos {
		s.lastPos, s.lastMove = pos, now
		if s.state != "playing" && pos > 0 {
			s.setState("playing", "")
		}
	}
	share := s.playing.Mode == "share"
	switch {
	case idle && now.Sub(s.loadAt) > 5*time.Second:
		s.scheduleReload("player idle")
	case share && now.Sub(s.lastMove) > 6*time.Second && now.Sub(s.loadAt) > 8*time.Second:
		// never leave a frozen desktop on the TV
		s.scheduleReload("live share stalled")
	case now.Sub(s.lastMove) > 25*time.Second && now.Sub(s.loadAt) > 30*time.Second:
		s.scheduleReload("playback stalled")
	case truthy(s.ipc.get("paused-for-cache")):
		s.state = "buffering"
	}
	if share {
		// keep the delay minimal: play slightly faster while data piles up (after a network hiccup)
		buf := num(s.ipc.get("demuxer-cache-duration"))
		want := s.shareSpeed
		if buf > 0.7 {
			want = 1.06
		} else if buf < 0.25 {
			want = 1.0
		}
		if buf > 4 && now.Sub(s.loadAt) > 10*time.Second { // far behind: rejoin at the newest key frame
			s.log("live share %.1f s behind: rejoining", buf)
			s.load()
			return
		}
		if want != s.shareSpeed {
			s.shareSpeed = want
			_ = s.ipc.set("speed", want)
		}
	}
	s.mu.Lock()
	s.health = map[string]any{
		"time_pos": pos, "buffer_s": num(s.ipc.get("demuxer-cache-duration")),
		"dropped": num(s.ipc.get("frame-drop-count")), "decoder_dropped": num(s.ipc.get("decoder-frame-drop-count")),
		"hwdec": s.ipc.get("hwdec-current"), "fps": num(s.ipc.get("estimated-vf-fps")),
		"mode": s.playing.Mode, "share_session": s.playing.Session,
	}
	if vp, ok := s.ipc.get("video-params").(map[string]any); ok {
		s.health["resolution"] = fmt.Sprintf("%.0fx%.0f", num(vp["w"]), num(vp["h"]))
	}
	s.mu.Unlock()
}

// ---------------------------------------------------------------- server API
func (s *sup) post(path string, body any, token string) (int, map[string]any, error) {
	b, _ := json.Marshal(body)
	req, _ := http.NewRequest("POST", s.cfg.Server+path, bytes.NewReader(b))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("User-Agent", "USAMV-Player/"+Version+" ("+s.cfg.DeviceID+")")
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	resp, err := s.http.Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()
	out := map[string]any{}
	data, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	_ = json.Unmarshal(data, &out)
	return resp.StatusCode, out, nil
}

func randomSecret() string {
	b := make([]byte, 32)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

func (s *sup) enrollLoop() {
	for {
		if s.getToken() != "" {
			time.Sleep(5 * time.Second)
			continue
		}
		secret := unseal(s.cfg.EnrollSecret)
		if s.cfg.EnrollID == "" || secret == "" {
			secret = randomSecret()
			sum := sha256.Sum256([]byte(secret))
			host, _ := os.Hostname()
			st, out, err := s.post("/api/device/enroll", map[string]any{
				"device_id": s.cfg.DeviceID, "hostname": host, "machine_id": machineID(),
				"secret_hash": hex.EncodeToString(sum[:]), "version": Version}, "")
			if err != nil || st != 200 {
				s.log("enroll request failed: %d %v %v", st, err, out)
				time.Sleep(10 * time.Second)
				continue
			}
			s.cfg.EnrollID, _ = out["request_id"].(string)
			s.cfg.EnrollSecret = seal(secret)
			s.enrollCode, _ = out["code"].(string)
			_ = s.cfg.save()
			s.log("enrollment requested: %s (code %s)", s.cfg.EnrollID, s.enrollCode)
		}
		st, out, err := s.post("/api/device/enroll/poll", map[string]any{"request_id": s.cfg.EnrollID, "secret": secret}, "")
		if err == nil && st == 200 {
			status, _ := out["status"].(string)
			if c, ok := out["code"].(string); ok && c != s.enrollCode {
				s.enrollCode = c
			}
			switch status {
			case "approved":
				tok, _ := out["token"].(string)
				s.cfg.SetToken(tok)
				s.cfg.EnrollID, s.cfg.EnrollSecret = "", ""
				_ = s.cfg.save()
				s.mu.Lock()
				s.token = tok
				s.mu.Unlock()
				s.log("enrolled as %s", s.cfg.DeviceID)
				continue
			case "rejected", "expired", "superseded", "collected":
				s.log("enrollment %s; asking again", status)
				s.cfg.EnrollID, s.cfg.EnrollSecret = "", ""
				_ = s.cfg.save()
				time.Sleep(30 * time.Second)
				continue
			}
		} else if st == 404 {
			s.cfg.EnrollID, s.cfg.EnrollSecret = "", ""
		}
		time.Sleep(5 * time.Second)
	}
}

// controlLoop long-polls the server for what this TV should show (player >= 1.1).
// Changes (a professor starts/stops sharing) arrive within a fraction of a second.
func (s *sup) controlLoop() {
	cl := &http.Client{Timeout: 40 * time.Second}
	known := ""
	for {
		tok := s.getToken()
		if tok == "" {
			time.Sleep(3 * time.Second)
			continue
		}
		req, _ := http.NewRequest("GET", s.cfg.Server+"/api/device/play?wait=25&known="+known, nil)
		req.Header.Set("Authorization", "Bearer "+tok)
		req.Header.Set("User-Agent", "USAMV-Player/"+Version+" ("+s.cfg.DeviceID+")")
		resp, err := cl.Do(req)
		if err != nil {
			time.Sleep(3 * time.Second)
			continue
		}
		var t struct {
			Key, Mode, URL, Session string
		}
		data, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<16))
		resp.Body.Close()
		if resp.StatusCode != 200 || json.Unmarshal(data, &t) != nil || t.Key == "" {
			time.Sleep(5 * time.Second) // old server or token not valid yet: playlist only
			continue
		}
		if t.Key != known {
			known = t.Key
			s.mu.Lock()
			s.target = playTarget{Key: t.Key, Mode: t.Mode, URL: t.URL, Session: t.Session}
			s.mu.Unlock()
			s.log("server: show %s", t.Key)
			select {
			case s.targetCh <- struct{}{}:
			default:
			}
		}
	}
}

func (s *sup) heartbeatLoop() {
	for {
		tok := s.getToken()
		if tok != "" {
			s.mu.Lock()
			body := map[string]any{"state": s.state, "error": s.lastErr, "restarts": s.restarts,
				"reconnects": s.reconnect, "uptime": int(time.Since(s.started).Seconds()),
				"version": Version, "os": osVersion()}
			for k, v := range s.health {
				body[k] = v
			}
			body["mpv"] = s.mpvVersion
			s.mu.Unlock()
			st, _, err := s.post("/api/device/heartbeat", body, tok)
			if st == 401 {
				s.log("server rejected the device token: re-enrolling")
				s.mu.Lock()
				s.token = ""
				s.mu.Unlock()
				s.cfg.SetToken("")
				_ = s.cfg.save()
			} else if err != nil {
				s.log("heartbeat: %v", err)
			}
		}
		time.Sleep(10 * time.Second)
	}
}
