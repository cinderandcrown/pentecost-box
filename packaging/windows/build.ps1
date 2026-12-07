# SCAFFOLD: not run, not tested. Stages an installer build on Windows.
# Needs: Inno Setup 6 (ISCC.exe), internet (to fetch embedded Python and wheels), a built copy of the app.
param(
  [string]$PythonVersion = "3.12.8",          # TODO: confirm the latest 3.12.x and pin its SHA-256 below
  [string]$PythonSha256  = "",                # TODO: required before a real build
  [string]$Out = "$PSScriptRoot\out"
)
$ErrorActionPreference = "Stop"
$Root  = Resolve-Path "$PSScriptRoot\..\.."
$Stage = Join-Path $PSScriptRoot "stage"
Remove-Item $Stage -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path "$Stage\python","$Stage\wheels" | Out-Null

# 1. embedded Python
$zip = Join-Path $Stage "python.zip"
Invoke-WebRequest "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip" -OutFile $zip
if ($PythonSha256) {
  if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $PythonSha256.ToUpper()) { throw "Python checksum mismatch" }
} else { Write-Warning "PythonSha256 not set: this build is not releasable." }
Expand-Archive $zip "$Stage\python"
# allow site-packages in the embeddable build: uncomment "import site" in the ._pth file
Get-ChildItem "$Stage\python\python*._pth" | ForEach-Object { (Get-Content $_) -replace '^#import site','import site' | Set-Content $_ }
Invoke-WebRequest "https://bootstrap.pypa.io/get-pip.py" -OutFile "$Stage\get-pip.py"

# 2. offline wheels (check each wheel's license; see docs/INSTALLER_PLAN.md about piper-tts)
& python -m pip download -r "$Root\requirements\value-windows.txt" -d "$Stage\wheels" --platform win_amd64 --python-version 3.12 --only-binary=:all:
& python -m pip wheel "$Root" --no-deps -w "$Stage\wheels"      # the app itself

# 3. licenses and first-run script
Copy-Item "$Root\LICENSE","$Root\NOTICE","$Root\THIRD_PARTY_LICENSES.md" $Stage
Copy-Item "$PSScriptRoot\firstrun.ps1" $Stage

# 4. compile
New-Item -ItemType Directory -Force -Path $Out | Out-Null
& ISCC.exe "$PSScriptRoot\pentecost-box.iss" "/O$Out"
Write-Host "Built $Out\PentecostBoxSetup.exe (UNSIGNED). Signing needs a certificate and Nicholas's approval."
