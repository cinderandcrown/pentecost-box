# SCAFFOLD: not run, not tested. First-run setup for the Windows installer.
# 1. If the Pentecost Box install drive is present, use its offline bundle.
# 2. Otherwise build the bundle by downloading, then verify SHA-256, install, and run the self test.
param([Parameter(Mandatory)][string]$AppDir)
$ErrorActionPreference = "Stop"
$py   = Join-Path $AppDir "python\python.exe"
$data = Join-Path $env:ProgramData "PentecostBox"
$work = Join-Path $data "bundle"
New-Item -ItemType Directory -Force -Path $data | Out-Null

function Show($pct, $msg) { Write-Progress -Activity "Pentecost Box setup" -Status $msg -PercentComplete $pct; Write-Host $msg }

Show 5 "Looking for the install drive..."
$drive = Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Root -and (Test-Path (Join-Path $_.Root "bundle.lock.json")) } | Select-Object -First 1
if ($drive) { $work = $drive.Root; Show 15 "Using the offline bundle on $($drive.Root)" }
else {
  Show 15 "Downloading models and Bibles (large files, needs internet once)..."
  # Existing command. TODO: progress callback and resumable downloads in the app (needs the code owner).
  & $py -m pentecost_box bundle build --out $work
  if ($LASTEXITCODE -ne 0) { throw "Download failed. Check the internet connection and run setup again." }
}

Show 60 "Checking every file (SHA-256)..."
& $py -m pentecost_box bundle verify $work
if ($LASTEXITCODE -ne 0) { throw "A file is damaged. Delete $work and run setup again." }

Show 75 "Installing models and Bibles..."
& $py -m pentecost_box bundle install $work
if ($LASTEXITCODE -ne 0) { throw "Install step failed." }

Show 95 "Running the self test..."
& $py -m pentecost_box selftest
if ($LASTEXITCODE -ne 0) { throw "Self test failed. See the log in $data." }
Show 100 "Done."
