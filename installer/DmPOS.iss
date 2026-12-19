; DmPOS installer recipe for Inno Setup 7 (6.3 and newer also work). Do not compile it directly:
; build-installer.bat builds dist\DmPOS first, then calls ISCC.exe.
; Output: installer_output\DmPOS-Setup-<version>.exe

; The built .exe. It is installed as ExeName; [InstallDelete] removes a copy left under this name.
#define ExeBuild  "DmPOS.exe"
#define Root      AddBackslash(SourcePath) + "..\"
#define DistDir   Root + "dist\DmPOS"

#if !FileExists(DistDir + "\" + ExeBuild)
  #error dist\DmPOS\DmPOS.exe does not exist yet. Run build-installer.bat (or build.bat) first.
#endif

; Version and displayed name come from DmPOS.exe (APP_VERSION, APP_NAME in app\paths.py via DmPOS.spec), so they
; never differ from the app. The folder names (Program Files\DmPOS, %APPDATA%\DmPOS) deliberately stay the same.
#define AppVer GetVersionNumbersString(DistDir + "\" + ExeBuild)
#define AppName Str(GetStringFileInfo(DistDir + "\" + ExeBuild, PRODUCT_NAME))
#if AppName == ""
  #error DmPOS.exe contains no app name (ProductName). Rebuild it with build-installer.bat.
#endif
; Name inside [Code] text (Pascal string): single quotes are doubled.
#define AppNameCode StringChange(AppName, "'", "''")
#define ExeName   AppName + ".exe"
#define ExeNameCode StringChange(ExeName, "'", "''")

[Setup]
; Never change AppId: Windows uses it to see that a new installer is an update, not another app.
AppId={{8F3C2A51-6B7D-4E0A-9C1F-3D5E7A9B2C41}
AppName={#AppName}
AppVersion={#AppVer}
AppVerName={#AppName} {#AppVer}
AppPublisher=denyz427
VersionInfoVersion={#AppVer}
VersionInfoDescription=Installer {#AppName}
DefaultDirName={autopf}\DmPOS
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Program Files needs Administrator rights. App data stays in the user's %APPDATA%\DmPOS, untouched on reinstall/removal.
PrivilegesRequired=admin
; DmPOS.exe is built by 64-bit Python.
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#Root}installer_output
OutputBaseFilename=DmPOS-Setup-{#AppVer}
SetupIconFile={#Root}app\assets\dmpos.ico
UninstallDisplayIcon={app}\{#ExeName}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Same as APP_MUTEX_NAME in app\winutil.py: setup asks to close a running DmPOS first.
AppMutex=DmPOS_Running_Mutex
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[UninstallDelete]
; Cached copy of the escpos printer profiles; settings and certificates are not touched.
Type: filesandordirs; Name: "{userappdata}\DmPOS\cache"

[InstallDelete]
; Reinstall: remove the installed libraries first, so they do not mix with the new ones.
Type: filesandordirs; Name: "{app}\_internal"
; The build result under its build name; an autostart pointing there is redirected in CurStepChanged. This section
; runs before [Icons]. If APP_NAME changes, add the .exe and shortcuts under the replaced name here.
Type: files; Name: "{app}\{#ExeBuild}"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Excludes: "\{#ExeBuild}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#DistDir}\{#ExeBuild}"; DestDir: "{app}"; DestName: "{#ExeName}"; Flags: ignoreversion
Source: "{#Root}docs\DmPOS-USER-GUIDE.html"; DestDir: "{app}\docs"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#ExeName}"
Name: "{autoprograms}\User Guide {#AppName}"; Filename: "{app}\docs\DmPOS-USER-GUIDE.html"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#ExeName}"; Tasks: desktopicon

[Run]
; runasoriginaluser: not as Administrator, so settings and autostart are saved in the cashier's own account.
Filename: "{app}\{#ExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  RunValue = 'DmPOS';   { the same as RUN_VALUE in app\winutil.py }

{ After install: an autostart pointing to another .exe in this folder (another name) is redirected to the new
  .exe, also in silent installs. One pointing to another copy of the app only gets a message. Other Windows
  accounts are repaired by the app itself when opened (winutil.repair_autostart). }
procedure CurStepChanged(CurStep: TSetupStep);
var
  Existing, NewExe: String;
begin
  if CurStep <> ssPostInstall then
    Exit;
  if not RegQueryStringValue(HKCU, RunKey, RunValue, Existing) then
    Exit;
  NewExe := ExpandConstant('{app}\{#ExeNameCode}');
  if Pos(Lowercase(NewExe), Lowercase(Existing)) > 0 then
    Exit;
  if Pos(Lowercase(ExpandConstant('{app}\')), Lowercase(Existing)) > 0 then
    RegWriteStringValue(HKCU, RunKey, RunValue, '"' + NewExe + '" --autostart')
  else if not WizardSilent then
    MsgBox('The {#AppNameCode} autostart on this PC still points to an old copy:' + #13#10 + Existing + #13#10#13#10 +
           'Once {#AppNameCode} is open: tab Status, untick "Run {#AppNameCode} automatically when ' +
           'Windows starts", then tick it again. After that the old copy folder may be deleted.',
           mbInformation, MB_OK);
end;

{ After removal: remove an autostart pointing to the folder that was just removed.
  Autostarts to other locations are not touched. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Existing: String;
begin
  if CurUninstallStep = usPostUninstall then
    if RegQueryStringValue(HKCU, RunKey, RunValue, Existing) then
      if Pos(Lowercase(ExpandConstant('{app}')), Lowercase(Existing)) > 0 then
        RegDeleteValue(HKCU, RunKey, RunValue);
end;
