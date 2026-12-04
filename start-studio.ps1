param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
python start_dual_studio.py
if ($LASTEXITCODE -ne 0) { throw '启动未完成，请查看上方提示。' }
if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:8765' }
