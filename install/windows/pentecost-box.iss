; Inno Setup script for a single signed PentecostBoxSetup.exe (optional, later).
; Wraps the same install.ps1 so there is one install path to maintain.
; Code signing needs a code-signing certificate (a purchase): until then Windows SmartScreen
; will warn on first run of an unsigned .exe; the .cmd launcher on the drive avoids that prompt.
[Setup]
AppName=Pentecost Box
AppVersion=0.1.0
DefaultDirName={autopf}\PentecostBox
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputBaseFilename=PentecostBoxSetup
Compression=lzma2/ultra64
SolidCompression=yes
DiskSpanning=yes
WizardStyle=modern

[Files]
Source: "..\..\*"; DestDir: "{tmp}\pbox"; Flags: recursesubdirs createallsubdirs ignoreversion deleteafterinstall; Excludes: "*.pyc,__pycache__,.git"

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{tmp}\pbox\install\windows\install.ps1"" -Drive ""{tmp}\pbox"""; Flags: waituntilterminated
