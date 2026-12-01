param(
    [string]$Program = (Join-Path $PSScriptRoot 'var/programs/jianggan-native-v1'),
    [ValidateRange(1, 65535)][int]$Port = 8766,
    [string]$ProgramsRoot = (Join-Path $PSScriptRoot 'var/programs'),
    [string]$RuntimeRoot = (Join-Path $PSScriptRoot 'var/runtime'),
    [switch]$NoBrowser
)
$ErrorActionPreference = 'Stop'
$Program = [IO.Path]::GetFullPath($Program)
$previewProgramID = $null
$previewManifest = Join-Path $Program 'program_manifest.json'
if (Test-Path -LiteralPath $previewManifest) {
    $previewProgramID = (Get-FileHash -LiteralPath $previewManifest -Algorithm SHA256).Hash.ToLowerInvariant()
}
$previewUrl = "http://127.0.0.1:$Port/"
$previewHealth = $null
try { $previewHealth = Invoke-RestMethod -Uri ($previewUrl + 'health') -TimeoutSec 2 } catch { }
if ($previewHealth) {
    if ($previewHealth.application -ne 'VF-Preview') { throw 'Port is used by another application.' }
    if ($previewProgramID -and $previewHealth.program_id -ne $previewProgramID) { throw 'The preview port is serving a different default program. Use another -Port or select a program in the running preview.' }
    if (-not $NoBrowser) { Start-Process $previewUrl }
    Write-Output $previewUrl
    exit 0
}
$previewLogDir = Join-Path $PSScriptRoot 'var/preview'
New-Item -ItemType Directory -Path $previewLogDir -Force | Out-Null
$previewPython = (Get-Command python -ErrorAction Stop).Source
$previewStartOptions = @{
    FilePath = $previewPython
    ArgumentList = @('-u', ('"' + (Join-Path $PSScriptRoot 'run_preview.py') + '"'),
        '--program', ('"' + $Program + '"'), '--port', $Port,
        '--programs-root', ('"' + [IO.Path]::GetFullPath($ProgramsRoot) + '"'),
        '--runtime-root', ('"' + [IO.Path]::GetFullPath($RuntimeRoot) + '"'))
    WorkingDirectory = $PSScriptRoot
    WindowStyle = 'Hidden'
    PassThru = $true
    RedirectStandardOutput = (Join-Path $previewLogDir 'server.log')
    RedirectStandardError = (Join-Path $previewLogDir 'error.log')
}
$previewProcess = Start-Process @previewStartOptions
for ($previewAttempt = 0; $previewAttempt -lt 60; $previewAttempt++) {
    Start-Sleep -Milliseconds 250
    if ($previewProcess.HasExited) { throw 'Preview exited. See var/preview/error.log.' }
    try {
        $previewHealth = Invoke-RestMethod -Uri ($previewUrl + 'health') -TimeoutSec 1
        if ($previewHealth.application -eq 'VF-Preview') {
            if (-not $NoBrowser) { Start-Process $previewUrl }
            Write-Output $previewUrl
            exit 0
        }
    } catch { }
}
throw 'Preview did not become ready. See var/preview/error.log.'
