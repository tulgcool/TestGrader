; Inno Setup script for TestGrader — builds a click-to-install Windows .exe.
;
; This script packages the PyInstaller one-folder output (..\dist\TestGrader\)
; into a single setup .exe with Start Menu + optional Desktop shortcuts, a proper
; uninstaller, the WebView2 runtime (for Windows 10), and automatic registration
; of the /grade-tests skill with the user's Claude Code — all with no terminal.
;
; DO NOT run this by hand. Use ..\installer\build_installer.ps1 which builds the
; app with PyInstaller, fetches the WebView2 bootstrapper into redist\, and then
; compiles this script with the Inno Setup command-line compiler (ISCC.exe).
;
; Requires Inno Setup 6+  (https://jrsoftware.org/isdl.php).

#define MyAppName "TestGrader"
; Version can be injected by build_installer.ps1 (/DMyAppVersion=x.y.z) from
; app/version.py; falls back to this default for a manual compile.
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppPublisher "TestGrader"
#define MyAppExeName "TestGrader.exe"
; Path to the PyInstaller output folder, relative to this .iss file.
#define DistDir "..\dist\TestGrader"
; WebView2 Evergreen bootstrapper, placed here by build_installer.ps1.
#define WebView2Setup "redist\MicrosoftEdgeWebview2Setup.exe"

[Setup]
; A stable, unique AppId keeps upgrades/uninstall consistent across versions.
AppId={{A7F3C2E1-9B4D-4E6A-8C1F-2D5B6E7A8C90}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
OutputDir=Output
OutputBaseFilename=TestGrader-Setup-{#MyAppVersion}
SetupIconFile=testgrader.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Per-machine install into Program Files needs admin; lets all users run it.
PrivilegesRequired=admin
; Smooth in-place upgrades for the in-app updater: close a running TestGrader
; (via Restart Manager) before replacing files, so a silent /VERYSILENT update
; doesn't fail on locked files.
CloseApplications=yes
RestartApplications=no
; Only build a 64-bit install (PyInstaller output is 64-bit).
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
InfoBeforeFile=PREINSTALL.txt

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; The whole PyInstaller one-folder bundle.
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
#ifndef NO_WEBVIEW2
; WebView2 bootstrapper — staged to a temp dir and deleted after install.
Source: "{#WebView2Setup}"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsWebView2
#endif

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
#ifndef NO_WEBVIEW2
; 1) Install the WebView2 runtime silently (no-op if already present / on Win 11).
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; \
    StatusMsg: "Installing the WebView2 runtime..."; Check: NeedsWebView2; \
    Flags: waituntilterminated
#endif
; 2) Register the /grade-tests skill with the logged-in user's Claude Code.
;    runasoriginaluser ensures %USERPROFILE%\.claude resolves to the real user,
;    not the elevated admin account.
Filename: "{app}\{#MyAppExeName}"; Parameters: "--install-skill"; \
    StatusMsg: "Registering the grading skill with Claude Code..."; \
    Flags: runasoriginaluser runhidden waituntilterminated
; 3) Offer to launch the app when the wizard finishes.
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; \
    Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
{ Returns the installed WebView2 Evergreen runtime version ('' if not present).
  The runtime publishes its version ("pv") under the EdgeUpdate Clients key. The
  per-machine install lands in the 32-bit registry view (WOW6432Node) on 64-bit
  Windows; the per-user install lands in HKCU. Check all the places it can be. }
{ Script-level constant — Pascal Script won't accept a local `const` block after
  `var` inside a function, so the WebView2 Clients registry key lives here. }
const
  WV2ClientKey = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function WebView2Version(): String;
var
  V: String;
begin
  Result := '';
  if RegQueryStringValue(HKLM32, WV2ClientKey, 'pv', V) then
    Result := V
  else if RegQueryStringValue(HKLM64, WV2ClientKey, 'pv', V) then
    Result := V
  else if RegQueryStringValue(HKCU, WV2ClientKey, 'pv', V) then
    Result := V;
end;

{ True when the runtime is absent or reports the "not installed" sentinel. }
function NeedsWebView2(): Boolean;
var
  V: String;
begin
  V := WebView2Version();
  Result := (V = '') or (V = '0.0.0.0');
end;

{ ---- Prerequisite gate ----------------------------------------------------
  The app drives the user's own Claude Code and converts .docx via Word or
  LibreOffice; we bundle neither. If a prerequisite is missing we abort the
  install up front (before any files are written) with a clear message. }

function OnPath(Exe: String): Boolean;
var
  RC: Integer;
begin
  { 'where' exits 0 when the executable is found on PATH. }
  Result := Exec('cmd.exe', '/C where ' + Exe, '', SW_HIDE,
                 ewWaitUntilTerminated, RC) and (RC = 0);
end;

function HasClaude(): Boolean;
begin
  Result := OnPath('claude') or OnPath('claude.cmd') or OnPath('claude.exe')
    or FileExists(GetEnv('USERPROFILE') + '\.local\bin\claude.exe')
    or FileExists(GetEnv('APPDATA') + '\npm\claude.cmd')
    or FileExists(GetEnv('LOCALAPPDATA') + '\Programs\claude\claude.exe');
end;

function HasWord(): Boolean;
begin
  Result := RegKeyExists(HKCR, 'Word.Application')
    or RegKeyExists(HKLM, 'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\winword.exe');
end;

function HasLibreOffice(): Boolean;
begin
  Result := FileExists(ExpandConstant('{pf}\LibreOffice\program\soffice.exe'))
    or FileExists(ExpandConstant('{pf32}\LibreOffice\program\soffice.exe'))
    or RegKeyExists(HKLM, 'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\soffice.exe');
end;

function InitializeSetup(): Boolean;
begin
  Result := True;
  if not HasClaude() then begin
    MsgBox('TestGrader needs Claude Code, which was not found.' + #13#10#13#10 +
      'Install Claude Code and run `claude` once to sign in, then run this '
      + 'installer again.' + #13#10#13#10 + 'Setup will now exit.',
      mbCriticalError, MB_OK);
    Result := False;
    Exit;
  end;
  if (not HasWord()) and (not HasLibreOffice()) then begin
    MsgBox('TestGrader needs a document converter for .docx exams, but neither '
      + 'Microsoft Word nor LibreOffice was found.' + #13#10#13#10 +
      'Install one of them (Word is preferred on Windows) and run this installer '
      + 'again.' + #13#10#13#10 + 'Setup will now exit.',
      mbCriticalError, MB_OK);
    Result := False;
    Exit;
  end;
end;
