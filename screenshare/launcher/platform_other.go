//go:build !windows

package main

import "os/exec"

func singleInstance(string) bool { return true }
func hide(*exec.Cmd)             {}
