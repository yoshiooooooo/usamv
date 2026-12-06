//go:build windows

package main

import (
	"debug/pe"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"
	"unsafe"

	winio "github.com/Microsoft/go-winio"
	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

func defaultDataDir() string {
	pd := os.Getenv("ProgramData")
	if pd == "" {
		pd = `C:\ProgramData`
	}
	return filepath.Join(pd, "USAMV")
}

func mpvPath() string {
	exe, _ := os.Executable()
	return filepath.Join(filepath.Dir(exe), "mpv", "mpv.exe")
}

func ipcPath() string { return fmt.Sprintf(`\\.\pipe\usamv-mpv-%d`, os.Getpid()) }

func cleanupIPC(p string) {}

func dialIPC(p string) (net.Conn, error) {
	t := 2 * time.Second
	return winio.DialPipe(p, &t)
}

func extraMpvArgs() []string { return []string{"--gpu-context=auto", "--gpu-api=auto"} }

func hideWindow(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
}

// ---- mpv dies with the supervisor (job object, kill-on-close) --------------
var job windows.Handle

func prepareChild(cmd *exec.Cmd) {}

func attachChild(cmd *exec.Cmd) {
	if job == 0 {
		h, err := windows.CreateJobObject(nil, nil)
		if err != nil {
			return
		}
		info := windows.JOBOBJECT_EXTENDED_LIMIT_INFORMATION{
			BasicLimitInformation: windows.JOBOBJECT_BASIC_LIMIT_INFORMATION{
				LimitFlags: windows.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
			},
		}
		if _, err := windows.SetInformationJobObject(h, windows.JobObjectExtendedLimitInformation,
			uintptr(unsafe.Pointer(&info)), uint32(unsafe.Sizeof(info))); err != nil {
			windows.CloseHandle(h)
			return
		}
		job = h
	}
	ph, err := windows.OpenProcess(windows.PROCESS_SET_QUOTA|windows.PROCESS_TERMINATE, false, uint32(cmd.Process.Pid))
	if err != nil {
		return
	}
	_ = windows.AssignProcessToJobObject(job, ph)
	windows.CloseHandle(ph)
}

// ---- never let Windows sleep or blank the screen while the player runs ------
var setThreadExecutionState = windows.NewLazySystemDLL("kernel32.dll").NewProc("SetThreadExecutionState")

const (
	esContinuous      = 0x80000000
	esSystemRequired  = 0x00000001
	esDisplayRequired = 0x00000002
)

func keepAwake() {
	runtime.LockOSThread() // ES_CONTINUOUS is bound to this thread
	for {
		setThreadExecutionState.Call(uintptr(esContinuous | esSystemRequired | esDisplayRequired))
		time.Sleep(60 * time.Second)
	}
}

// ---- single instance per Windows session ------------------------------------
func singleInstance(name string) (func(), bool) {
	n, _ := windows.UTF16PtrFromString(`Local\` + name)
	h, err := windows.CreateMutex(nil, false, n)
	if err == windows.ERROR_ALREADY_EXISTS {
		if h != 0 {
			windows.CloseHandle(h)
		}
		return func() {}, false
	}
	if err != nil {
		return func() {}, true
	}
	return func() { windows.CloseHandle(h) }, true
}

// stopOthers terminates every other usamv-player.exe (mpv dies with them).
func stopOthers() {
	snap, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return
	}
	defer windows.CloseHandle(snap)
	var pe windows.ProcessEntry32
	pe.Size = uint32(unsafe.Sizeof(pe))
	self := uint32(os.Getpid())
	for err = windows.Process32First(snap, &pe); err == nil; err = windows.Process32Next(snap, &pe) {
		name := strings.ToLower(windows.UTF16ToString(pe.ExeFile[:]))
		if name == "usamv-player.exe" && pe.ProcessID != self {
			if h, e := windows.OpenProcess(windows.PROCESS_TERMINATE, false, pe.ProcessID); e == nil {
				_ = windows.TerminateProcess(h, 0)
				windows.CloseHandle(h)
			}
		}
	}
}

func machineID() string {
	k, err := registry.OpenKey(registry.LOCAL_MACHINE, `SOFTWARE\Microsoft\Cryptography`, registry.QUERY_VALUE|registry.WOW64_64KEY)
	if err != nil {
		return ""
	}
	defer k.Close()
	v, _, _ := k.GetStringValue("MachineGuid")
	return v
}

func osVersion() string {
	v := windows.RtlGetVersion()
	return fmt.Sprintf("Windows %d.%d build %d", v.MajorVersion, v.MinorVersion, v.BuildNumber)
}

// ---- DPAPI (machine scope: readable by any account on this PC only) ---------
const cryptprotectUIForbidden = 0x1
const cryptprotectLocalMachine = 0x4

func protect(b []byte) ([]byte, error) {
	if len(b) == 0 {
		return nil, nil
	}
	in := windows.DataBlob{Size: uint32(len(b)), Data: &b[0]}
	var out windows.DataBlob
	if err := windows.CryptProtectData(&in, nil, nil, 0, nil, cryptprotectUIForbidden|cryptprotectLocalMachine, &out); err != nil {
		return nil, err
	}
	defer windows.LocalFree(windows.Handle(unsafe.Pointer(out.Data)))
	return append([]byte(nil), unsafe.Slice(out.Data, out.Size)...), nil
}

func unprotect(b []byte) ([]byte, error) {
	if len(b) == 0 {
		return nil, nil
	}
	in := windows.DataBlob{Size: uint32(len(b)), Data: &b[0]}
	var out windows.DataBlob
	if err := windows.CryptUnprotectData(&in, nil, nil, 0, nil, cryptprotectUIForbidden, &out); err != nil {
		return nil, err
	}
	defer windows.LocalFree(windows.Handle(unsafe.Pointer(out.Data)))
	return append([]byte(nil), unsafe.Slice(out.Data, out.Size)...), nil
}

// diagnoseImports explains a failed mpv start (e.g. 0xC0000139 = entry point not
// found): it resolves every function mpv.exe imports, using the DLL from mpv's own
// folder when present (as Windows does), and lists what is missing.
func diagnoseImports(exe string) string {
	f, err := pe.Open(exe)
	if err != nil {
		return "cannot read " + exe + ": " + err.Error()
	}
	defer f.Close()
	syms, err := f.ImportedSymbols()
	if err != nil {
		return "cannot read imports: " + err.Error()
	}
	dir := filepath.Dir(exe)
	handles := map[string]windows.Handle{}
	var missing []string
	for _, s := range syms {
		i := strings.LastIndex(s, ":")
		if i < 0 {
			continue
		}
		fn, dll := s[:i], s[i+1:]
		key := strings.ToLower(dll)
		h, seen := handles[key]
		if !seen {
			path := dll
			if _, e := os.Stat(filepath.Join(dir, dll)); e == nil {
				path = filepath.Join(dir, dll)
			}
			h, err = windows.LoadLibraryEx(path, 0, 0)
			if err != nil {
				missing = append(missing, dll+" (cannot load: "+err.Error()+")")
				h = 0
			}
			handles[key] = h
		}
		if h == 0 || fn == "" {
			continue
		}
		if _, err := windows.GetProcAddress(h, fn); err != nil {
			missing = append(missing, dll+"!"+fn)
		}
	}
	for _, h := range handles {
		if h != 0 {
			windows.FreeLibrary(h)
		}
	}
	if len(missing) == 0 {
		return "all imports resolve"
	}
	if len(missing) > 12 {
		missing = append(missing[:12], fmt.Sprintf("… %d more", len(missing)-12))
	}
	return "missing: " + strings.Join(missing, ", ")
}
