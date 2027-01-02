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

[UninstallDelete]
Type: files; Name: "{app}\updated"
Type: files; Name: "{app}\{#App}.exe.old"
Type: filesandordirs; Name: "{app}\_internal.old"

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
// The old version is set aside before anything is written: a file in use
// then stops the setup with the old version whole. It comes back if the setup
// fails later.
var
  Aside, Done: Boolean;

function FindWindowEx(Parent, After: HWND; Name, Title: UINT_PTR): HWND;
  external 'FindWindowExW@user32.dll stdcall';
function GetWindowThreadProcessId(Wnd: HWND; var Pid: DWORD): DWORD;
  external 'GetWindowThreadProcessId@user32.dll stdcall';
function IsWindowVisible(Wnd: HWND): Integer;
  external 'IsWindowVisible@user32.dll stdcall';

function Old(Name: String): String;
begin
  Result := ExpandConstant('{app}\') + Name;
end;

// File by file: a folder can't be renamed while a program uses a library in
// it, the library itself can
function MoveTree(Source, Target: String): Boolean;
var
  Row: TFindRec;
begin
  Result := ForceDirectories(Target);
  if Result and FindFirst(Source + '\*', Row) then
    try
      repeat
        if (Row.Name <> '.') and (Row.Name <> '..') then
          if Row.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0 then
            Result := MoveTree(Source + '\' + Row.Name,
                               Target + '\' + Row.Name)
          else begin
            Result := RenameFile(Source + '\' + Row.Name,
                                 Target + '\' + Row.Name);
            if not Result then
              Log('In use: ' + Source + '\' + Row.Name);
          end;
      until not Result or not FindNext(Row);
    finally
      FindClose(Row);
    end;
  if Result then RemoveDir(Source);
end;

procedure Restore;
begin
  if DirExists(Old('_internal.old')) then begin
    DelTree(Old('_internal'), True, True, True);
    if not RenameFile(Old('_internal.old'), Old('_internal')) then
      MoveTree(Old('_internal.old'), Old('_internal'));
  end;
  if FileExists(Old('{#App}.exe.old')) then begin
    DeleteFile(Old('{#App}.exe'));
    RenameFile(Old('{#App}.exe.old'), Old('{#App}.exe'));
  end;
end;

// True if a CNC Studio of this folder has its window. Without one it is
// closed but stuck: ended
function StillOpen: Boolean;
var
  Service, Rows, P: Variant;
  I: Integer;
  Wnd: HWND;
  Pid, Id: DWORD;
  Seen: Boolean;
begin
  Result := False;
  try
    Service := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Service.ConnectServer('.', 'root\CIMV2');
    Rows := Service.ExecQuery('SELECT * FROM Win32_Process WHERE ' +
      'Name = "{#App}.exe"');
    for I := 0 to Rows.Count - 1 do begin
      P := Rows.ItemIndex(I);
      if VarIsNull(P.ExecutablePath) then Continue;
      if CompareText(P.ExecutablePath, Old('{#App}.exe')) <> 0 then Continue;
      Seen := False;
      Id := P.ProcessId;
      Wnd := FindWindowEx(0, 0, 0, 0);
      while (Wnd <> 0) and not Seen do begin
        GetWindowThreadProcessId(Wnd, Pid);
        Seen := (Pid = Id) and (IsWindowVisible(Wnd) <> 0);
        Wnd := FindWindowEx(0, Wnd, 0, 0);
      end;
      if Seen then begin
        Log('{#App} is still open');
        Result := True;
      end else begin
        Log('{#App} is closed but still there: ended');
        P.Terminate();
      end;
    end;
  except
    Log('StillOpen: ' + GetExceptionMessage);
  end;
end;

function SetAside(Each: Boolean): Boolean;
begin
  Result := True;
  if FileExists(Old('{#App}.exe')) then
    Result := RenameFile(Old('{#App}.exe'), Old('{#App}.exe.old'));
  if Result and DirExists(Old('_internal')) then begin
    if Each then begin
      Result := MoveTree(Old('_internal'), Old('_internal.old'));
      if not Result then
        MoveTree(Old('_internal.old'), Old('_internal'));
    end else
      Result := RenameFile(Old('_internal'), Old('_internal.old'));
    if not Result then
      RenameFile(Old('{#App}.exe.old'), Old('{#App}.exe'));
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  I, Tries: Integer;
  Each: Boolean;
begin
  Result := '';
  if DirExists(Old('_internal.old')) or FileExists(Old('{#App}.exe.old')) then
    if FileExists(Old('updated')) then begin
      // the old version, still in use at the end of the last update
      DelTree(Old('_internal.old'), True, True, True);
      DeleteFile(Old('{#App}.exe.old'));
    end else  // left by a setup that was killed
      Restore;
  DeleteFile(Old('updated'));
  if WizardSilent then Tries := 80 else Tries := 20;
  Each := False;
  for I := 1 to Tries do begin
    // the program closes in a second or two. Something else may hold the
    // folder for good: then file by file, but never under an open program
    if I mod 10 = 0 then Each := not StillOpen;
    Aside := SetAside(Each);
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
    if DirExists(Old('_internal.old')) or FileExists(Old('{#App}.exe.old'))
    then
      SaveStringToFile(Old('updated'), '', False);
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
