param(
    [switch]$Uninstall
)
$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$CliPath = Join-Path $RepoRoot 'verseforge_cli.py'
if (-not (Test-Path -LiteralPath $CliPath)) {
    throw "未找到 verseforge_cli.py：$CliPath"
}

$PreferredPythons = @(
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python314\python.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe')
)
$PythonExe = $PreferredPythons | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if (-not $PythonExe) {
    $PythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCmd) { throw '需要 Python 3.11+。请从 python.org 安装，并勾选 Add Python to PATH。' }
    $PythonExe = $PythonCmd.Source
}
& $PythonExe -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) { throw '需要 Python 3.11 或更新版本，请安装 Python 并勾选 Add Python to PATH。' }
$ActionPackageDir = Join-Path $RepoRoot 'poem_action_package'
$HasActionPackage = Test-Path -LiteralPath $ActionPackageDir
$ShimDir = Join-Path $HOME '.local\bin'
$ShimPath = Join-Path $ShimDir 'verseforge.cmd'

$MarkerStart = '# >>> verseforge >>>'
$MarkerEnd = '# <<< verseforge <<<'

$ProfileTargets = @(
    (Join-Path $HOME 'Documents\WindowsPowerShell\Microsoft.PowerShell_profile.ps1'),
    (Join-Path $HOME 'Documents\PowerShell\Microsoft.PowerShell_profile.ps1')
)

function Remove-ProfileBlock {
    param([string]$FilePath)
    if (-not (Test-Path -LiteralPath $FilePath)) { return }
    $content = Get-Content -LiteralPath $FilePath -Raw -Encoding UTF8
    if ($null -eq $content) { return }
    $pattern = "(?ms)\r?\n?$([regex]::Escape($MarkerStart)).*?$([regex]::Escape($MarkerEnd))\r?\n?"
    $updated = [regex]::Replace($content, $pattern, "`r`n").TrimEnd()
    if ($updated) {
        Set-Content -LiteralPath $FilePath -Value ($updated + "`r`n") -Encoding UTF8
    } else {
        Set-Content -LiteralPath $FilePath -Value '' -Encoding UTF8
    }
}

if ($Uninstall) {
    if (Test-Path -LiteralPath $ShimPath) {
        Remove-Item -LiteralPath $ShimPath -Force
    }
    foreach ($pf in $ProfileTargets) {
        Remove-ProfileBlock -FilePath $pf
    }
    Write-Output "已卸载 verseforge PowerShell 命令。"
    exit 0
}

# Check the source entrypoint before changing the user's command registration.
& $PythonExe -c "import importlib.util, sys; sys.exit(0 if all(importlib.util.find_spec(p) for p in ('yaml', 'paramiko')) else 1)"
if ($LASTEXITCODE -ne 0) {
    & $PythonExe -m pip install 'PyYAML>=6,<7' 'paramiko>=3'
    if ($LASTEXITCODE -ne 0) { throw 'PyYAML / Paramiko 安装失败，尚未修改终端命令。' }
}
& $PythonExe -u $CliPath --help | Out-Null
if ($LASTEXITCODE -ne 0) { throw '命令入口检查失败，尚未修改终端命令。' }

New-Item -ItemType Directory -Path $ShimDir -Force | Out-Null
$cmdActionLine = if ($HasActionPackage) { "if not defined VF_POEM_ACTION_PACKAGE set `"VF_POEM_ACTION_PACKAGE=$ActionPackageDir`"`r`n" } else { '' }
$cmdContent = "@echo off`r`nset PYTHONUTF8=1`r`n$cmdActionLine`"$PythonExe`" -u `"$CliPath`" %*`r`nexit /b %ERRORLEVEL%`r`n"
[System.IO.File]::WriteAllText($ShimPath, $cmdContent, [System.Text.UTF8Encoding]::new($false))

$QuotedPython = $PythonExe.Replace("'", "''")
$QuotedCli = $CliPath.Replace("'", "''")
$QuotedActionPackage = $ActionPackageDir.Replace("'", "''")
$psActionLine = if ($HasActionPackage) { "`r`n    if (-not `$env:VF_POEM_ACTION_PACKAGE) { `$env:VF_POEM_ACTION_PACKAGE = '$QuotedActionPackage' }" } else { '' }
$psBlock = @"
$MarkerStart
function global:verseforge {
    `$prevEncoding = [Console]::OutputEncoding
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(`$false)
    `$env:PYTHONUTF8 = '1'$psActionLine
    try {
        & '$QuotedPython' -u '$QuotedCli' @args
    } finally {
        [Console]::OutputEncoding = `$prevEncoding
    }
}
$MarkerEnd
"@

foreach ($pf in $ProfileTargets) {
    $parent = Split-Path -Parent $pf
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
    Remove-ProfileBlock -FilePath $pf
    $existing = if (Test-Path -LiteralPath $pf) { Get-Content -LiteralPath $pf -Raw -Encoding UTF8 } else { '' }
    $prefix = if ($existing -and $existing.Trim()) { $existing.TrimEnd() + "`r`n`r`n" } else { '' }
    [System.IO.File]::WriteAllText($pf, $prefix + $psBlock + "`r`n", [System.Text.UTF8Encoding]::new($true))
}

if ($HasActionPackage -and -not [Environment]::GetEnvironmentVariable('VF_POEM_ACTION_PACKAGE', 'User')) {
    [Environment]::SetEnvironmentVariable('VF_POEM_ACTION_PACKAGE', $ActionPackageDir, 'User')
}
$UserPath = [string][Environment]::GetEnvironmentVariable('Path', 'User')
if ($ShimDir -notin ($UserPath -split ';')) {
    [Environment]::SetEnvironmentVariable('Path', ($UserPath.TrimEnd(';') + ';' + $ShimDir).TrimStart(';'), 'User')
}

Write-Output "已注册 PowerShell 命令 verseforge（免编译直连源码）："
Write-Output "  CMD 垫片：$ShimPath"
foreach ($pf in $ProfileTargets) {
    Write-Output "  PowerShell Profile：$pf"
}
Write-Output '请重新打开终端，运行 verseforge；默认打开 Gen08 现代诗／古代诗创作与排演控制台。'
