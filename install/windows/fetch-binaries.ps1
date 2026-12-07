# Run on the Windows reference rig WITH internet, before `pbox bundle build`:
#   powershell -ExecutionPolicy Bypass -File fetch-binaries.ps1 -Out C:\pbox-bin -PythonVersion 3.12.10
# Downloads the newest llama.cpp Windows CUDA build (the highest CUDA version offered, which the
# RTX 50-series needs) plus its CUDA runtime, and the Python installer, into one folder that
# `pbox bundle build --binaries` packs. Pin the release once it passes the Pentecost Bench.
param([string]$Out = "C:\pbox-bin", [string]$Tag = "", [string]$PythonVersion = "3.12.10")
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path "$Out\llama", "$Out\python" | Out-Null
$api = if ($Tag) { "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/$Tag" } else { "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest" }
$rel = Invoke-RestMethod $api
$cuda = $rel.assets | Where-Object { $_.name -match "bin-win-cuda-([\d.]+)-x64\.zip$" -and $_.name -notmatch "^cudart" } |
  Sort-Object { [version]([regex]::Match($_.name, "cuda-([\d.]+)").Groups[1].Value) } -Descending | Select-Object -First 1
if (-not $cuda) { throw "no Windows CUDA build in release $($rel.tag_name)" }
$ver = [regex]::Match($cuda.name, "cuda-([\d.]+)").Groups[1].Value
$rt = $rel.assets | Where-Object { $_.name -match "^cudart-.*cuda-$ver-x64\.zip$" } | Select-Object -First 1
foreach ($a in @($cuda, $rt)) { if ($a) {
  $zip = Join-Path $env:TEMP $a.name
  Invoke-WebRequest $a.browser_download_url -OutFile $zip
  Expand-Archive -Force $zip "$Out\llama"
} }
"$($rel.tag_name) cuda-$ver" | Set-Content "$Out\llama\llama.cpp.version"
Invoke-WebRequest "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-amd64.exe" -OutFile "$Out\python\python-$PythonVersion-amd64.exe"
Write-Host "Done: $Out (llama.cpp $($rel.tag_name), CUDA $ver)"
