param([Parameter(Mandatory=$true)][string]$Folder)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$outputFolder = (Resolve-Path -LiteralPath $Folder).Path
$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $speaker.SelectVoice('Microsoft Huihui Desktop')
    $speaker.Rate = 0
    $speaker.Volume = 85
    foreach ($xml in Get-ChildItem -LiteralPath $outputFolder -Filter '*.ssml') {
        $wavePath = [System.IO.Path]::ChangeExtension($xml.FullName, '.source.wav')
        $speaker.SetOutputToWaveFile($wavePath)
        $speaker.SpeakSsml([System.IO.File]::ReadAllText($xml.FullName))
        $speaker.SetOutputToNull()
        Write-Output $wavePath
    }
} finally { $speaker.Dispose() }
