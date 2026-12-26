; SPDX-License-Identifier: GPL-2.0-only
; CNC Studio installer. Usage: ISCC /DVersion=0.9.0 packaging\installer.iss
#ifndef Version
  #error Version is missing
#endif
#define App "CNC Studio"

[Setup]
AppId={{6B0C7A52-3C0E-4E57-9C3B-2B0D5B7C9A41}
AppName={#App}
AppVersion={#Version}
AppPublisher={#App}
AppPublisherURL=https://github.com/Darkmind64/cnc-studio
AppSupportURL=https://github.com/Darkmind64/cnc-studio/issues
DefaultDirName={autopf}\{#App}
DefaultGroupName={#App}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE.md
OutputDir=..\dist
OutputBaseFilename=CNC-Studio-{#Version}-setup
SetupIconFile=..\cncstudio\cncstudio.ico
UninstallDisplayIcon={app}\{#App}.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
CloseApplications=yes

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
fr.Assoc=Ouvrir les fichiers .nc, .gcode et .ngc avec CNC Studio
en.Assoc=Open .nc, .gcode and .ngc files with CNC Studio
fr.Busy=Un fichier de CNC Studio est encore utilisé. Fermez CNC Studio, attendez une minute, puis recommencez. La version actuelle n'a pas été touchée.
en.Busy=A file of CNC Studio is still in use. Close CNC Studio, wait a minute, then try again. The current version was not touched.
fr.Program=Programme G-code
en.Program=G-code program

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "assoc"; Description: "{cm:Assoc}"; Flags: unchecked

[Files]
Source: "..\dist\{#App}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#App}"; Filename: "{app}\{#App}.exe"
Name: "{autodesktop}\{#App}"; Filename: "{app}\{#App}.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\CNCStudio.Program"; ValueType: string; ValueData: "{cm:Program}"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\CNCStudio.Program\DefaultIcon"; ValueType: string; ValueData: "{app}\{#App}.exe,0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\CNCStudio.Program\shell\open\command"; ValueType: string; ValueData: """{app}\{#App}.exe"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.nc\OpenWithProgids"; ValueType: string; ValueName: "CNCStudio.Program"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.gcode\OpenWithProgids"; ValueType: string; ValueName: "CNCStudio.Program"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.ngc\OpenWithProgids"; ValueType: string; ValueName: "CNCStudio.Program"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "{#App}"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\{#App}.exe"; Description: "{cm:LaunchProgram,{#App}}"; Flags: nowait postinstall skipifsilent
; After an update from the program (silent)
Filename: "{app}\{#App}.exe"; Flags: nowait skipifnotsilent runasoriginaluser

[Code]
// The old version is set aside in one move, before anything is written: a
// file in use then stops the setup with the old version whole. It comes back
// if the setup fails later.
var
  Aside, Done: Boolean;

function Old(Name: String): String;
begin
  Result := ExpandConstant('{app}\') + Name;
end;

procedure Restore;
begin
  if DirExists(Old('_internal.old')) then begin
    DelTree(Old('_internal'), True, True, True);
    RenameFile(Old('_internal.old'), Old('_internal'));
  end;
  if FileExists(Old('{#App}.exe.old')) then begin
    DeleteFile(Old('{#App}.exe'));
    RenameFile(Old('{#App}.exe.old'), Old('{#App}.exe'));
  end;
end;

function SetAside: Boolean;
begin
  Result := True;
  if FileExists(Old('{#App}.exe')) then
    Result := RenameFile(Old('{#App}.exe'), Old('{#App}.exe.old'));
  if Result and DirExists(Old('_internal')) then begin
    Result := RenameFile(Old('_internal'), Old('_internal.old'));
    if not Result then
      RenameFile(Old('{#App}.exe.old'), Old('{#App}.exe'));
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  I, Tries: Integer;
begin
  Result := '';
  // left by a setup that was killed
  if DirExists(Old('_internal.old')) or FileExists(Old('{#App}.exe.old')) then
    Restore;
  if WizardSilent then Tries := 80 else Tries := 20;
  for I := 1 to Tries do begin
    Aside := SetAside;
    if Aside then Exit;
    Sleep(500);
  end;
  Result := CustomMessage('Busy');
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then begin
    Done := True;
    DelTree(Old('_internal.old'), True, True, True);
    DeleteFile(Old('{#App}.exe.old'));
  end;
end;

procedure DeinitializeSetup;
var
  Code: Integer;
begin
  if Done or (Pos('/SILENT', Uppercase(GetCmdTail)) = 0) and not Aside then
    Exit;
  if Aside then Restore;
  // an update from the program: open the version still there
  if Pos('/SILENT', Uppercase(GetCmdTail)) > 0 then
    if FileExists(Old('{#App}.exe')) then
      Exec(Old('{#App}.exe'), '--update-failed', '', SW_SHOWNORMAL,
           ewNoWait, Code);
end;
