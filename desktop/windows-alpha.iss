; Internal non-commercial Windows x64 alpha installer. No publication yet.
[Setup]
AppId=TrackToFile.OfflineAlpha
AppName=Track to File (Alpha)
AppVersion=0.1.0-alpha.1
VersionInfoVersion=0.1.0.0
DefaultDirName={localappdata}\Programs\Track to File Alpha
DefaultGroupName=Track to File Alpha
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
OutputDir={#InstallerDir}
OutputBaseFilename=Track-to-File-0.1.0-alpha.1-windows-x64
UninstallDisplayIcon={app}\Track to File.exe
CloseApplications=yes
RestartApplications=no
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Files]
Source: "{#PackageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Track to File (Alpha)"; Filename: "{app}\Track to File.exe"
