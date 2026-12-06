; USAMV Player – one universal installer for all 14 mini PCs.
; Build: installer/build.sh  ->  dist/USAMV-Player-Setup.exe
; Silent install for IT:  USAMV-Player-Setup.exe /S /PC=05
Unicode true
SetCompressor /SOLID lzma
RequestExecutionLevel admin
ManifestDPIAware true

!define APP      "USAMV Player"
!define VERSION  "1.0.2"
!define SERVER   "https://usamv.tune-worx.com"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\USAMVPlayer"
!define RUNKEY   "Software\Microsoft\Windows\CurrentVersion\Run"

Name "${APP}"
OutFile "..\dist\USAMV-Player-Setup.exe"
InstallDir "$PROGRAMFILES64\USAMV Player"
BrandingText "USAMV · Ecrane campus"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "FileDescription" "${APP} Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "USAMV"

!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"

!define MUI_ICON "usamv.ico"
!define MUI_UNICON "usamv.ico"
!define MUI_ABORTWARNING

Var PcList
Var PcChoice        ; "01".."14"
Var PrevPc

Page custom PcPage PcPageLeave
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "USAMV Player needs 64-bit Windows 10 or 11."
    Abort
  ${EndIf}
  SetRegView 64
  SetShellVarContext all
  StrCpy $PcChoice ""
  ; previous selection (re-install / update keeps the same PC by default)
  ReadRegStr $PrevPc HKLM "${UNINSTKEY}" "DevicePC"
  ; /PC=05 on the command line (silent installs)
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/PC=" $1
  ${IfNot} ${Errors}
    IntOp $2 $1 + 0
    ${If} $2 >= 1
    ${AndIf} $2 <= 14
      IntFmt $PcChoice "%02d" $2
    ${EndIf}
  ${EndIf}
  ${If} ${Silent}
  ${AndIf} $PcChoice == ""
    StrCpy $PcChoice $PrevPc
  ${EndIf}
  ${If} ${Silent}
  ${AndIf} $PcChoice == ""
    Abort
  ${EndIf}
FunctionEnd

Function PcPage
  !insertmacro MUI_HEADER_TEXT "Which mini PC is this?" "Select the number of this computer, then click Install."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 24u "Every TV has its own stream. Pick the number written on this mini PC. All other settings (server, stream, startup) are configured automatically."
  Pop $0
  ${NSD_CreateListBox} 0 30u 100% 110u ""
  Pop $PcList
  ${ForEach} $1 1 14 + 1
    IntFmt $2 "%02d" $1
    ${NSD_LB_AddString} $PcList "PC $2"
  ${Next}
  ${If} $PrevPc != ""
    ${NSD_LB_SelectString} $PcList "PC $PrevPc"
  ${EndIf}
  ; turn "Next" into "Install"
  GetDlgItem $0 $HWNDPARENT 1
  SendMessage $0 ${WM_SETTEXT} 0 "STR:&Install"
  nsDialogs::Show
FunctionEnd

Function PcPageLeave
  ${NSD_LB_GetSelection} $PcList $0
  ${If} $0 == ""
    MessageBox MB_ICONEXCLAMATION "Select the number of this mini PC (PC 01 - PC 14)."
    Abort
  ${EndIf}
  StrCpy $PcChoice $0 2 3   ; "PC 05" -> "05"
FunctionEnd

Section "Install"
  SetRegView 64
  SetShellVarContext all
  ; stop a running copy (update / re-install)
  IfFileExists "$INSTDIR\usamv-player.exe" 0 +2
    nsExec::Exec '"$INSTDIR\usamv-player.exe" --stop'
  nsExec::Exec 'taskkill /F /T /IM usamv-player.exe'
  Sleep 800

  SetOutPath "$INSTDIR"
  File "..\player\build\usamv-player.exe"
  File "usamv.ico"
  SetOutPath "$INSTDIR\mpv"
  File "vendor\mpv\mpv.exe"
  File "vendor\mpv\d3dcompiler_43.dll"
  ; current Khronos Vulkan loader: mpv.exe imports vulkan-1.dll and old GPU drivers ship
  ; an outdated copy that makes Windows refuse to start mpv (0xC0000139)
  File "vendor\vulkan\vulkan-1.dll"
  SetOutPath "$INSTDIR\mpv\mpv"
  File "vendor\mpv\mpv\fonts.conf"
  SetOutPath "$INSTDIR\licenses"
  File "licenses\*.txt"
  File "vendor\vulkan\LICENSE-vulkan-loader.txt"

  ; configuration (writable by the normal Windows user that runs the player)
  CreateDirectory "$APPDATA\USAMV"
  FileOpen $0 "$APPDATA\USAMV\install.json" w
  FileWrite $0 '{"server": "${SERVER}", "device_id": "pc$PcChoice"}$\r$\n'
  FileClose $0
  nsExec::Exec 'icacls "$APPDATA\USAMV" /grant *S-1-5-32-545:(OI)(CI)M /T /Q'

  ; start with Windows for any user who logs on (no admin rights needed to run)
  WriteRegStr HKLM "${RUNKEY}" "USAMV Player" '"$INSTDIR\usamv-player.exe"'

  ; dedicated signage PC: never sleep / blank on mains power
  nsExec::Exec 'powercfg /change standby-timeout-ac 0'
  nsExec::Exec 'powercfg /change monitor-timeout-ac 0'
  nsExec::Exec 'powercfg /change hibernate-timeout-ac 0'

  CreateShortCut "$SMPROGRAMS\USAMV Player.lnk" "$INSTDIR\usamv-player.exe" "" "$INSTDIR\usamv.ico"
  CreateShortCut "$DESKTOP\USAMV Player.lnk" "$INSTDIR\usamv-player.exe" "" "$INSTDIR\usamv.ico"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayName" "${APP} (PC $PcChoice)"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${UNINSTKEY}" "Publisher" "USAMV"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\usamv.ico"
  WriteRegStr HKLM "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegStr HKLM "${UNINSTKEY}" "DevicePC" "$PcChoice"
  WriteRegDWORD HKLM "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINSTKEY}" "NoRepair" 1

  ; launch now as the logged-on (non-elevated) user, full screen
  Exec '"$WINDIR\explorer.exe" "$INSTDIR\usamv-player.exe"'
  SetAutoClose true
SectionEnd

Section "Uninstall"
  SetRegView 64
  SetShellVarContext all
  nsExec::Exec '"$INSTDIR\usamv-player.exe" --stop'
  nsExec::Exec 'taskkill /F /T /IM usamv-player.exe'
  Sleep 800
  DeleteRegValue HKLM "${RUNKEY}" "USAMV Player"
  Delete "$SMPROGRAMS\USAMV Player.lnk"
  Delete "$DESKTOP\USAMV Player.lnk"
  RMDir /r "$INSTDIR\mpv"
  RMDir /r "$INSTDIR\licenses"
  Delete "$INSTDIR\usamv-player.exe"
  Delete "$INSTDIR\usamv.ico"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  RMDir /r "$APPDATA\USAMV"
  DeleteRegKey HKLM "${UNINSTKEY}"
SectionEnd
