; EG Bar per-user installer (no admin). Built in CI: iscc /DMyVersion=2.0.0 packaging\windows\installer.iss
#ifndef MyVersion
  #define MyVersion "0.0.0"
#endif

[Setup]
AppId=com.eg.egbar
AppName=EG Bar
AppVersion={#MyVersion}
AppPublisher=EG
DefaultDirName={localappdata}\Programs\EG Bar
DefaultGroupName=EG Bar
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=EG-Bar-windows-x64-setup
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
CloseApplications=yes
RestartApplications=no
UninstallDisplayName=EG Bar
UninstallDisplayIcon={app}\egbar.exe
SetupIconFile=egbar.ico

[Tasks]
Name: "autostart"; Description: "Start EG Bar when I log in"; Flags: checkedonce

[Files]
Source: "..\..\dist\egbar\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\EG Bar"; Filename: "{app}\egbar.exe"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "EG Bar"; ValueData: """{app}\egbar.exe"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
; no postinstall flag: it also runs after a silent in-app update, so EG Bar comes back by itself
Filename: "{app}\egbar.exe"; Flags: nowait

[UninstallRun]
Filename: "{cmd}"; Parameters: "/c taskkill /im egbar.exe /f"; Flags: runhidden; RunOnceId: "StopEGBar"
