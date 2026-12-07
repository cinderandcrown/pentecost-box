# Starts the natural-voice server on THIS computer only (127.0.0.1:8885). No internet is used.
# Usage: start-natural-voice.ps1 [-Root C:\ProgramData\PentecostBox] [-Venv C:\ProgramData\PentecostBox\tts-venv]
param([string]$Root = "C:\ProgramData\PentecostBox", [string]$Venv = "", [string]$Src = "", [int]$Port = 8885)
if (-not $Venv) { $Venv = Join-Path $Root "tts-venv" }
if (-not $Src) { $Src = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)) }
$env:PYTHONNOUSERSITE = "1"; $env:PYTHONPATH = $Src; $env:HF_HUB_OFFLINE = "1"; $env:TRANSFORMERS_OFFLINE = "1"
$cfg = Join-Path $Root "tts-server.json"
$args = @("-m", "pentecost_box.tts.server", "--host", "127.0.0.1", "--port", $Port, "--models-dir", (Join-Path $Root "models\tts"))
if (Test-Path $cfg) { $args += @("--config", $cfg) }
Start-Process (Join-Path $Venv "Scripts\python.exe") -ArgumentList $args -WindowStyle Hidden -WorkingDirectory $Src `
  -RedirectStandardOutput (Join-Path $Root "tts-server.log") -RedirectStandardError (Join-Path $Root "tts-server.err.log")
"Natural voice starting on 127.0.0.1:$Port (the first sentence takes a few seconds while it warms up)."
