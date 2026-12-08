# Pentecost Box: one-command install for Windows 10 and 11.
#
#   powershell -ExecutionPolicy Bypass -File install\easy\install.ps1          # from a downloaded copy
#   irm https://raw.githubusercontent.com/cinderandcrown/pentecost-box/main/install/easy/install.ps1 | iex
#
# Options are passed on to setup_box.py, for example:  install.ps1 --dry-run   or   install.ps1 --test --yes
# Everything goes in %LOCALAPPDATA%\PentecostBox. No administrator rights are needed. Nothing here turns off
# Windows Defender or SmartScreen, and it does not change the firewall. When Pentecost Box first starts, Windows
# itself asks "Allow access?": tick Private networks only, so phones on the church Wi-Fi can reach it.
# Safe to run again: it only does what is still missing.
# Native programs (pip, python) print warnings on stderr; "Stop" would turn those into a failed install, so they are
# checked by exit code instead. A progress bar makes Invoke-WebRequest many times slower in Windows PowerShell 5.
$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
$PbArgs = $args
$script:ExitCode = 0
$PbHome  = if ($env:PBOX_HOME) { $env:PBOX_HOME } else { Join-Path $env:LOCALAPPDATA "PentecostBox" }
$RepoZip = "https://codeload.github.com/cinderandcrown/pentecost-box/zip/refs/heads/main"
function Say($t)  { Write-Host "`n==> $t" -ForegroundColor Yellow }
function Ok($t)   { Write-Host "    ok $t" -ForegroundColor Green }
# "exit" would close the volunteer's PowerShell window (and the message with it) when this is run as irm | iex,
# so a stop is a throw that the wrapper at the bottom catches.
function Write-Stop($t) { Write-Host "`nSTOPPED: $t" -ForegroundColor Red; $script:ExitCode = 1; throw "PBSTOP" }

try { & {
Say "Pentecost Box setup (folder: $PbHome)"
New-Item -ItemType Directory -Force -Path $PbHome -ErrorAction Stop | Out-Null

# ---- 1. Python 3.10 or newer (the py launcher, or python on PATH)
function Find-Python {
  foreach ($v in @("3.12", "3.13", "3.11", "3.10")) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
      $p = & py "-$v" -c "import sys; print(sys.executable)" 2>$null
      if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() }
    }
  }
  $c = Get-Command python -ErrorAction SilentlyContinue
  if ($c -and $c.Source -notlike "*WindowsApps*") {
    $p = & $c.Source -c "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')" 2>$null
    if ($p) { return $p.Trim() }
  }
  return $null
}
$Py = Find-Python
if (-not $Py) {
  Write-Host "    Python 3.10 or newer is needed. It can be installed for your user only (no administrator rights)."
  if (Get-Command winget -ErrorAction SilentlyContinue) {
    $a = Read-Host "    Install Python 3.12 now with winget? [Y/n]"
    if ($a -eq "" -or $a -match "^[yY]") {
      winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
      $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
      $Py = Find-Python
    }
  }
  if (-not $Py) { Write-Stop "Install Python 3.12 from https://www.python.org/downloads/windows/ (tick 'Add python.exe to PATH'), then run this again." }
}
Ok "Python: $(& $Py --version 2>&1)"

# ---- 2. the program: this copy, or download it
$Src = $null
if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot "setup_box.py")) -and (Test-Path (Join-Path $PSScriptRoot "..\..\pyproject.toml"))) {
  $Src = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
  Ok "using this copy of Pentecost Box: $Src"
} else {
  Say "Downloading Pentecost Box"
  $zip = Join-Path $PbHome "app.zip"; $tmp = Join-Path $PbHome "app.new"
  Invoke-WebRequest -UseBasicParsing -Uri $RepoZip -OutFile $zip -ErrorAction Stop
  if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp -ErrorAction Stop }
  Expand-Archive -Path $zip -DestinationPath $tmp -Force -ErrorAction Stop
  $inner = Get-ChildItem $tmp -Directory | Select-Object -First 1
  $Src = Join-Path $PbHome "app"
  if (Test-Path $Src) { Remove-Item -Recurse -Force $Src -ErrorAction Stop }
  Move-Item $inner.FullName $Src -ErrorAction Stop
  Remove-Item -Recurse -Force $tmp, $zip -ErrorAction Stop
  Ok "program in $Src"
}

# ---- 3. private Python environment
$Venv = Join-Path $PbHome "venv"
$VPy  = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $VPy)) {
  Say "Making a private Python environment"
  & $Py -m venv $Venv
  if ($LASTEXITCODE -ne 0) { Write-Stop "Could not make the Python environment in $Venv." }
}
Say "Installing Pentecost Box into it (a few minutes the first time)"
& $VPy -m pip install -q --disable-pip-version-check --upgrade pip | Out-Null
$env:PYTHONWARNINGS = "ignore"
& $VPy -m pip install -q --disable-pip-version-check $Src
$env:PYTHONWARNINGS = $null
if ($LASTEXITCODE -ne 0) { Write-Stop "The Python packages did not install. Check the internet connection and run this again." }
Ok "Pentecost Box installed"

# ---- 4. hardware, models, Ollama, settings, shortcut, start (shared with Mac and Linux)
& $VPy (Join-Path $Src "install\easy\setup_box.py") --home $PbHome @PbArgs
$script:ExitCode = $LASTEXITCODE
} } catch {
  if ($_.Exception.Message -ne "PBSTOP") { Write-Host "`nSTOPPED: $($_.Exception.Message)" -ForegroundColor Red; $script:ExitCode = 1 }
}
if ($PSCommandPath) { exit $script:ExitCode }
