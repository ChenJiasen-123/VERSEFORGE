param(
    [ValidateSet('check', 'upload', 'play', 'stop')][string]$Action = 'check',
    [string]$RobotIP,
    [string]$Program,
    [string]$RobotUser = 'robot',
    [int]$Port = 22,
    [string]$Identity,
    [string]$RemoteSDK = '/workspace/sdk(2)(1)/sdk',
    [string]$RemoteRoot = '/workspace/verseforge-programs',
    [string]$DDSProfile,
    [int]$DomainID = 100,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
if (-not $RobotIP) { $RobotIP = Read-Host '机器人最新 IP' }
$robotArgs = @((Join-Path $PSScriptRoot 'run_robot.py'), $Action, '--host', $RobotIP,
    '--user', $RobotUser, '--port', $Port, '--remote-sdk', $RemoteSDK, '--remote-root', $RemoteRoot,
    '--domain-id', $DomainID)
if ($Identity) { $robotArgs += @('--identity', $Identity) }
if ($DDSProfile) { $robotArgs += @('--dds-profile', $DDSProfile) }
if ($Program) { $robotArgs += @('--program', $Program) }
if ($DryRun) { $robotArgs += '--dry-run' }
& python @robotArgs
exit $LASTEXITCODE
