# Pentecost Box installer for Windows 10/11 x64 with an NVIDIA RTX card (value rig and dev rig).
# Started by "Install Pentecost Box (Windows).cmd" on the drive. Works with no internet.
param(
  [string]$Drive = (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)),
  [string]$Profile = "",
  [int]$Port = 80,
  [switch]$Online
)
$ErrorActionPreference = "Stop"
$Host.UI.RawUI.WindowTitle = "Pentecost Box setup"
function Say($t) { Write-Host "`n==> $t" -ForegroundColor Yellow }
function Ok($t)  { Write-Host "    ok $t" -ForegroundColor Green }
function Stop-Setup($t) { Write-Host "`nSTOPPED: $t" -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }

$App  = Join-Path $env:ProgramFiles "PentecostBox"
$Data = Join-Path $env:ProgramData "PentecostBox"

# ------------------------------------------------------------ 1. this computer
Say "Checking this computer"
if (-not [Environment]::Is64BitOperatingSystem) { Stop-Setup "Pentecost Box needs 64-bit Windows." }
$gpu = ""
try { $gpu = (& nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>$null | Select-Object -First 1) } catch {}
if (-not $gpu) { Stop-Setup "No NVIDIA graphics driver found. Install the NVIDIA driver for your RTX card first (it can be on this drive under drivers\)." }
if (-not $Profile) { $Profile = if ($gpu -match "4080|4090") { "dev-rtx4080-windows" } else { "value-rtx5060ti-16gb" } }
Ok "$gpu -> profile $Profile"
$free = (Get-PSDrive -Name ($env:SystemDrive.TrimEnd(':'))).Free / 1GB
if ($free -lt 30) { Stop-Setup ("Only {0:N0} GB free on {1}. The install needs about 30 GB." -f $free, $env:SystemDrive) }

# ------------------------------------------------------------ 2. the bundle
Say "Looking for the offline bundle"
$Bundle = $Drive
if (-not (Test-Path (Join-Path $Bundle "bundle.lock.json")) -and -not (Test-Path (Join-Path $Bundle "data.bin"))) {
  Stop-Setup "No bundle found next to this installer. Copy the whole drive again."
}
Ok "bundle at $Bundle"

# ------------------------------------------------------------ 3. Python (bundled installer, silent)
Say "Installing Python"
$Py = Join-Path $App "python\python.exe"
if (-not (Test-Path $Py)) {
  $pyExe = Get-ChildItem -Path (Join-Path $Bundle "payload\bin\python"), (Join-Path $Bundle "payload\python"), (Join-Path $Bundle "tools") -Filter "python-3.12*-amd64.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($pyExe) {
    Start-Process -Wait -FilePath $pyExe.FullName -ArgumentList "/quiet","InstallAllUsers=1","PrependPath=0","Include_test=0","Include_launcher=0","TargetDir=`"$App\python`""
  } elseif ($Online) {
    winget install -e --id Python.Python.3.12 --scope machine --location "$App\python" --silent --accept-package-agreements --accept-source-agreements
  } else { Stop-Setup "The drive has no Python installer (payload\python). Rebuild the bundle." }
}
if (-not (Test-Path $Py)) { Stop-Setup "Python did not install." }
Ok "Python ready"

# ------------------------------------------------------------ 4. program and packages
Say "Setting up the program"
New-Item -ItemType Directory -Force -Path $App, $Data | Out-Null
& $Py -m venv "$App\venv"
$VPy = "$App\venv\Scripts\python.exe"
$wheels = Join-Path $Bundle "payload\wheels"; if (-not (Test-Path $wheels)) { $wheels = Join-Path $Bundle "tools\wheels" }
if (Test-Path (Join-Path $Bundle "data.bin")) {
  & $VPy -m pip install -q --no-index --find-links (Join-Path $Bundle "tools\wheels") cryptography
  Say "The bundle is sealed. Enter its passphrase."
  $stage = Join-Path $App ".staging"
  & $VPy (Join-Path $Bundle "install\lib\unseal.py") (Join-Path $Bundle "data.bin") $stage
  if ($LASTEXITCODE -ne 0) { Stop-Setup "Could not unseal the bundle (wrong passphrase?)." }
  $Bundle = $stage; $wheels = Join-Path $Bundle "payload\wheels"
}
$src = Join-Path $Bundle "payload\app"
Copy-Item -Recurse -Force "$src\*" (New-Item -ItemType Directory -Force -Path "$App\app").FullName
$req = "$App\app\requirements\value-windows.txt"
if (Test-Path $wheels) { & $VPy -m pip install -q --no-index --find-links $wheels -r $req }
elseif ($Online) { & $VPy -m pip install -q -r $req }
else { Stop-Setup "The drive has no Python packages (payload\wheels)." }
if ($LASTEXITCODE -ne 0) { Stop-Setup "Python packages failed to install." }
& $VPy -m pip install -q --no-deps --no-build-isolation "$App\app"
Ok "program installed in $App"

# ------------------------------------------------------------ 5. settings, models, Bibles
@"
[box]
profile = "$Profile"
install_dir = "$($App -replace '\\','/')"
http_port = $Port
"@ | Set-Content -Encoding UTF8 (Join-Path $Data "site.toml")
Say "Checking and copying models and Bibles (this takes a while)"
$env:PBOX_DATA_DIR = $Data
& "$App\venv\Scripts\pbox.exe" bundle install $Bundle
if ($LASTEXITCODE -ne 0) { Stop-Setup "The bundle failed its checks. Copy the drive again." }
if (-not (Test-Path "$App\bin\llama\llama-server.exe") -and $Profile -ne "dev-rtx4080-windows") {
  Stop-Setup "The drive has no llama-server for Windows (payload\bin\llama). Rebuild the bundle."
}
Ok "models and programs in place"

# ------------------------------------------------------------ 6. firewall, start at logon, shortcuts
Say "Letting phones reach the box"
Remove-NetFirewallRule -DisplayName "Pentecost Box" -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName "Pentecost Box" -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Private -RemoteAddress LocalSubnet `
  -Program "$App\venv\Scripts\python.exe" | Out-Null
Ok "firewall opened for port $Port (Pentecost Box only)"
$action  = New-ScheduledTaskAction -Execute "$App\venv\Scripts\pythonw.exe" -Argument "-m pentecost_box serve" -WorkingDirectory $Data
$trigger = New-ScheduledTaskTrigger -AtLogOn
$set     = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
$prin    = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -RunLevel Highest -LogonType Interactive
Register-ScheduledTask -TaskName "Pentecost Box" -Action $action -Trigger $trigger -Settings $set -Principal $prin -Force | Out-Null
[Environment]::SetEnvironmentVariable("PBOX_DATA_DIR", $Data, "Machine")
$url = if ($Port -eq 80) { "http://127.0.0.1/console" } else { "http://127.0.0.1:$Port/console" }
$ws = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath("CommonDesktopDirectory"), (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs"))) {
  $lnk = $ws.CreateShortcut((Join-Path $dir "Pentecost Box.lnk"))
  $lnk.TargetPath = "explorer.exe"; $lnk.Arguments = $url; $lnk.Save()
}
Start-ScheduledTask -TaskName "Pentecost Box"
Ok "starts by itself when you sign in; shortcut on the desktop"

# ------------------------------------------------------------ 7. self test
Say "Self test"
& "$App\venv\Scripts\pbox.exe" selftest
if ($LASTEXITCODE -ne 0) { Stop-Setup "The self test failed. See the messages above." }
if (Test-Path (Join-Path $App ".staging")) { Remove-Item -Recurse -Force (Join-Path $App ".staging") }
Say "Pentecost Box is ready."
Write-Host "    The console opens now. Forge will walk you through the rest."
Start-Sleep 3; Start-Process $url
Read-Host "Press Enter to close"
