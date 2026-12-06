package main

import (
	"encoding/base64"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

// Config lives in %ProgramData%\USAMV\config.json (written by the installer,
// updated by the player). The device token is DPAPI-encrypted on Windows.
type Config struct {
	Server   string `json:"server"`
	DeviceID string `json:"device_id"`
	TokenEnc string `json:"token_enc,omitempty"`
	// pending enrollment (survives restarts so the approval code stays the same)
	EnrollID     string `json:"enroll_id,omitempty"`
	EnrollSecret string `json:"enroll_secret_enc,omitempty"`
}

func dataDir() string {
	if d := os.Getenv("USAMV_HOME"); d != "" {
		return d
	}
	return defaultDataDir()
}

func configPath() string { return filepath.Join(dataDir(), "config.json") }

// install.json is written by the installer (server + selected PC). config.json is
// the player's own state. Re-installing with another PC number starts a fresh
// enrollment; re-installing with the same number keeps the existing credential.
func loadConfig() (*Config, error) {
	inst := &Config{}
	if b, err := os.ReadFile(filepath.Join(dataDir(), "install.json")); err == nil {
		_ = json.Unmarshal(b, inst)
	}
	c := &Config{}
	if b, err := os.ReadFile(configPath()); err == nil {
		_ = json.Unmarshal(b, c)
	}
	inst.DeviceID = strings.ToLower(strings.TrimSpace(inst.DeviceID))
	if inst.DeviceID != "" && inst.DeviceID != strings.ToLower(c.DeviceID) {
		c = &Config{Server: inst.Server, DeviceID: inst.DeviceID}
		if err := os.MkdirAll(dataDir(), 0o755); err == nil {
			_ = c.save()
		}
	}
	if inst.Server != "" {
		c.Server = inst.Server
	}
	c.Server = strings.TrimRight(strings.TrimSpace(c.Server), "/")
	if c.Server == "" {
		c.Server = "https://usamv.tune-worx.com"
	}
	c.DeviceID = strings.ToLower(strings.TrimSpace(c.DeviceID))
	if c.DeviceID == "" {
		return nil, fmt.Errorf("device_id missing in %s", configPath())
	}
	return c, nil
}

func (c *Config) save() error {
	b, _ := json.MarshalIndent(c, "", "  ")
	tmp := configPath() + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, configPath())
}

func (c *Config) Token() string { return unseal(c.TokenEnc) }
func (c *Config) SetToken(t string) {
	c.TokenEnc = seal(t)
}

func seal(s string) string {
	if s == "" {
		return ""
	}
	b, err := protect([]byte(s))
	if err != nil {
		return ""
	}
	return base64.StdEncoding.EncodeToString(b)
}

func unseal(s string) string {
	if s == "" {
		return ""
	}
	raw, err := base64.StdEncoding.DecodeString(s)
	if err != nil {
		return ""
	}
	b, err := unprotect(raw)
	if err != nil {
		return ""
	}
	return string(b)
}

// ---- small rotating log (max ~2 MB on disk) --------------------------------
var logMu sync.Mutex

func openLog(name string) func(string, ...any) {
	dir := filepath.Join(dataDir(), "logs")
	_ = os.MkdirAll(dir, 0o755)
	path := filepath.Join(dir, name+".log")
	return func(format string, a ...any) {
		logMu.Lock()
		defer logMu.Unlock()
		if st, err := os.Stat(path); err == nil && st.Size() > 1<<20 {
			_ = os.Rename(path, path+".1")
		}
		f, err := os.OpenFile(path, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644)
		if err != nil {
			return
		}
		defer f.Close()
		fmt.Fprintf(f, "%s %s\n", time.Now().Format("2006-01-02 15:04:05"), fmt.Sprintf(format, a...))
	}
}
