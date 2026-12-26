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
fr.Program=Programme G-code
en.Program=G-code program

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "assoc"; Description: "{cm:Assoc}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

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
