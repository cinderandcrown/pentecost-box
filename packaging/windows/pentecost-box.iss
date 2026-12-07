; SCAFFOLD: not compiled, not tested, not signed. See packaging/windows/README.md.
; install/windows/pentecost-box.iss is the older plan that wraps install.ps1; this one bundles Python and wheels.
#define AppName "Pentecost Box"
#define AppVersion "0.1.0"
#define Publisher "Cinder and Crown LLC"

[Setup]
AppId={{TODO-GENERATE-A-GUID}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#Publisher}
AppPublisherURL=https://cinderandcrown.si
DefaultDirName={autopf}\PentecostBox
DefaultGroupName={#AppName}
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=PentecostBoxSetup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\..\LICENSE
; SignTool=... is added only when a code-signing certificate exists (a purchase; needs approval).

[Tasks]
Name: "desktopicon"; Description: "Put an icon on the desktop"; Flags: checkedonce
Name: "autostart";   Description: "Start Pentecost Box when I sign in (recommended)"; Flags: checkedonce
Name: "service";     Description: "Advanced: run as a Windows service instead (no audio capture; needs testing)"; Flags: unchecked

[Files]
Source: "stage\python\*";  DestDir: "{app}\python";  Flags: recursesubdirs createallsubdirs
Source: "stage\wheels\*";  DestDir: "{app}\wheels";  Flags: recursesubdirs
Source: "stage\get-pip.py"; DestDir: "{app}"
Source: "stage\firstrun.ps1"; DestDir: "{app}"
Source: "stage\LICENSE";   DestDir: "{app}"
Source: "stage\NOTICE";    DestDir: "{app}"
Source: "stage\THIRD_PARTY_LICENSES.md"; DestDir: "{app}"

[Icons]
; Shortcuts open the console in the default browser. 8090 is the port used in testing; use the profile's port.
Name: "{group}\Pentecost Box";       Filename: "http://127.0.0.1:8090/console"
Name: "{autodesktop}\Pentecost Box"; Filename: "http://127.0.0.1:8090/console"; Tasks: desktopicon
; TODO: confirm the default port per profile, and start the server first if it is not running.

[Run]
; 1. install pip and the offline wheels (no internet)
Filename: "{app}\python\python.exe"; Parameters: """{app}\get-pip.py"" --no-index --find-links ""{app}\wheels"""; Flags: runhidden waituntilterminated; StatusMsg: "Setting up Python..."
Filename: "{app}\python\python.exe"; Parameters: "-m pip install --no-index --find-links ""{app}\wheels"" pentecost-box"; Flags: runhidden waituntilterminated; StatusMsg: "Installing Pentecost Box..."
; 2. first-run setup: offline bundle from the drive, or download and verify
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\firstrun.ps1"" -AppDir ""{app}"""; Flags: waituntilterminated; StatusMsg: "Setting up speech and translation (this can take a while)..."
; 3. firewall: web port only, Private profile, local subnet
Filename: "powershell.exe"; Parameters: "-NoProfile -Command ""New-NetFirewallRule -DisplayName 'Pentecost Box web' -Direction Inbound -Protocol TCP -LocalPort 8090 -Action Allow -Profile Private -RemoteAddress LocalSubnet"""; Flags: runhidden
; 4. auto-start (Scheduled Task at sign-in)
Filename: "schtasks.exe"; Parameters: "/Create /F /TN ""Pentecost Box"" /SC ONLOGON /RL HIGHEST /TR """"{app}\python\pythonw.exe"" -m pentecost_box serve"""; Flags: runhidden; Tasks: autostart

[UninstallRun]
Filename: "schtasks.exe"; Parameters: "/Delete /F /TN ""Pentecost Box"""; Flags: runhidden
Filename: "powershell.exe"; Parameters: "-NoProfile -Command ""Remove-NetFirewallRule -DisplayName 'Pentecost Box web' -ErrorAction SilentlyContinue"""; Flags: runhidden
; Data in %ProgramData%\PentecostBox (sessions, Bibles) is kept on uninstall unless the user runs Quick wipe first.
