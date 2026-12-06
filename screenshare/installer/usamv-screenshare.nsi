; USAMV · Partajează ecranul – one universal installer for every professor's laptop.
; Build: screenshare/build.sh  ->  dist/USAMV-ScreenShare-Setup.exe
; Silent install for IT:  USAMV-ScreenShare-Setup.exe /S
; Nothing to choose: the server address is built in; each laptop is approved once by the
; administrator (or automatically while "registration" is open in Administrare).
Unicode true
SetCompressor /SOLID lzma
RequestExecutionLevel admin
ManifestDPIAware true

!define APP       "USAMV Partajează ecranul"
!define VERSION   "1.0.0"
!define SERVER    "https://usamv.tune-worx.com"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\USAMVScreenShare"
!define RUNKEY    "Software\Microsoft\Windows\CurrentVersion\Run"
!define SRC       "..\build\win\USAMV ScreenShare"

Name "${APP}"
OutFile "..\..\dist\USAMV-ScreenShare-Setup.exe"
InstallDir "$PROGRAMFILES64\USAMV ScreenShare"
BrandingText "USAMV · Ecrane campus"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "FileDescription" "${APP} – instalare"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "USAMV"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!include "WinVer.nsh"

!define MUI_ICON "..\usamv-share.ico"
!define MUI_UNICON "..\usamv-share.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "USAMV · Partajează ecranul"
!define MUI_WELCOMEPAGE_TEXT "Aplicația îți arată ecranul laptopului pe televizoarele USAMV.$\r$\n$\r$\nDupă instalare apare un buton mic pe marginea dreaptă a ecranului și pornește singură cu Windows. Partajarea începe doar când alegi televizoarele și apeși „Începe partajarea”.$\r$\n$\r$\nApasă Instalează."
!define MUI_FINISHPAGE_TITLE "Gata"
!define MUI_FINISHPAGE_TEXT "Butonul „Partajează” e pe marginea dreaptă a ecranului.$\r$\n$\r$\nLa prima pornire, laptopul trebuie aprobat o singură dată de administratorul USAMV (îți arată un cod)."

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Romanian"


Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Aplicația are nevoie de Windows 10 sau 11 pe 64 de biți."
    Abort
  ${EndIf}
  ${IfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "Aplicația are nevoie de Windows 10 sau 11."
    Abort
  ${EndIf}
  SetRegView 64
  SetShellVarContext all
FunctionEnd

Section "Install"
  SetRegView 64
  SetShellVarContext all
  ; stop a running copy (update / re-install)
  nsExec::Exec 'taskkill /F /T /IM USAMV-ScreenShare.exe'
  nsExec::Exec 'taskkill /F /T /IM USAMV-ScreenShare-App.exe'
  Sleep 1000
  RMDir /r "$INSTDIR\app"

  SetOutPath "$INSTDIR"
  File "${SRC}\USAMV-ScreenShare.exe"
  File "..\usamv-share.ico"
  SetOutPath "$INSTDIR\app"
  File /r "${SRC}\app\*.*"

  ; server address (fixed; no setting for professors)
  FileOpen $0 "$INSTDIR\app\resources\app\config.json" w
  FileWrite $0 '{"server": "${SERVER}"}$\r$\n'
  FileClose $0

  ; start with Windows for every user who logs on (never starts sharing by itself)
  WriteRegStr HKLM "${RUNKEY}" "USAMV ScreenShare" '"$INSTDIR\USAMV-ScreenShare.exe"'

  CreateShortCut "$SMPROGRAMS\USAMV Partajeaza ecranul.lnk" "$INSTDIR\USAMV-ScreenShare.exe" "" "$INSTDIR\usamv-share.ico"
  CreateShortCut "$DESKTOP\USAMV Partajeaza ecranul.lnk" "$INSTDIR\USAMV-ScreenShare.exe" "" "$INSTDIR\usamv-share.ico"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayName" "${APP}"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${UNINSTKEY}" "Publisher" "USAMV"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\usamv-share.ico"
  WriteRegStr HKLM "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINSTKEY}" "NoRepair" 1

  ; launch now as the logged-on (non-elevated) user
  Exec '"$WINDIR\explorer.exe" "$INSTDIR\USAMV-ScreenShare.exe"'
SectionEnd

Section "Uninstall"
  SetRegView 64
  SetShellVarContext all
  nsExec::Exec 'taskkill /F /T /IM USAMV-ScreenShare.exe'
  nsExec::Exec 'taskkill /F /T /IM USAMV-ScreenShare-App.exe'
  Sleep 1000
  DeleteRegValue HKLM "${RUNKEY}" "USAMV ScreenShare"
  Delete "$SMPROGRAMS\USAMV Partajeaza ecranul.lnk"
  Delete "$DESKTOP\USAMV Partajeaza ecranul.lnk"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\USAMV-ScreenShare.exe"
  Delete "$INSTDIR\usamv-share.ico"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  ; this user's approval and logs (other Windows users keep theirs until they are removed)
  SetShellVarContext current
  RMDir /r "$APPDATA\USAMV ScreenShare"
  SetShellVarContext all
  DeleteRegKey HKLM "${UNINSTKEY}"
SectionEnd
