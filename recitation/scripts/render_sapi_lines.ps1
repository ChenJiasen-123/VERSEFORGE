param(
    [Parameter(Mandatory = $true)][string]$Folder,
    [string]$VoiceName = 'Microsoft Huihui Desktop'
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$outputFolder = (Resolve-Path -LiteralPath $Folder).Path
$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voices = @($speaker.GetInstalledVoices() | Where-Object { $_.Enabled })
    $selected = $voices | Where-Object { $_.VoiceInfo.Name -eq $VoiceName } | Select-Object -First 1
    if (-not $selected) {
        $selected = $voices | Where-Object { $_.VoiceInfo.Culture.Name -like 'zh*' } | Select-Object -First 1
    }
    if (-not $selected) {
        $selected = $voices | Select-Object -First 1
    }
    if ($selected) {
        $speaker.SelectVoice($selected.VoiceInfo.Name)
    }
    $speaker.Rate = 0
    $speaker.Volume = 90
    foreach ($xml in (Get-ChildItem -LiteralPath $outputFolder -Filter '*.ssml' | Sort-Object Name)) {
        $wavePath = [System.IO.Path]::ChangeExtension($xml.FullName, '.raw.wav')
        $speaker.SetOutputToWaveFile($wavePath)
        $speaker.SpeakSsml([System.IO.File]::ReadAllText($xml.FullName, [System.Text.Encoding]::UTF8))
        $speaker.SetOutputToNull()
        Write-Output $wavePath
    }
} finally {
    $speaker.Dispose()
}
