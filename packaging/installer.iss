; Inno Setup 6 script for BatterySense AI
; Compile with: iscc packaging\installer.iss
; Output: dist\installer\BatterySenseAI-Setup.exe

#define MyAppName "BatterySense AI"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "BatterySense AI Project"
#define MyAppExeName "BatterySenseAI.exe"

[Setup]
AppId={{B7F42A1E-4C19-4F9C-8B2E-9A5D12E34C10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=BatterySenseAI-Setup
SetupIconFile=batterysense.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\BatterySenseAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

; User data (SQLite history, UI settings, reports, trained ML models) lives under
; %LOCALAPPDATA%\BatterySense\ and is intentionally preserved across upgrades and uninstalls.
