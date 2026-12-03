; Inno Setup script for Nandland Studio (per-user Windows installer, no Admin/UAC needed).
; Build locally or in CI after PyInstaller:
;   iscc installer/nandland_studio.iss

#define MyAppName "Nandland Studio"
#ifndef MyAppVersion
  #define MyAppVersion "0.2.4"
#endif
#define MyAppPublisher "Nandland"
#define MyAppURL "https://nandland.com"
#define MyAppExeName "NandlandStudio.exe"

[Setup]
AppId={{B3D6A4E1-9F2C-4A8D-8E51-7C3F9D2A1B04}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL=https://github.com/russell-merrick/nandland-studio
AppUpdatesURL=https://github.com/russell-merrick/nandland-studio/releases
DefaultDirName={autopf}\Nandland Studio
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Nandland-Studio-Setup
SetupIconFile=..\resources\icons\nandland_studio.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\NandlandStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#MyAppExeName}"; Flags: nowait skipifnotsilent

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  // Windowless NandlandStudio.exe cannot be closed via Restart Manager WM_CLOSE,
  // so terminate any running instance cleanly before overwriting files.
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAppExeName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(800);
  Result := '';
end;
