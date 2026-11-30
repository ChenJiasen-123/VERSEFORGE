param([Parameter(Mandatory=$true)][string]$Folder, [ValidateSet(0,16000,24000)][int]$SampleRate=0)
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
        if ($SampleRate -gt 0) {
            $format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo($SampleRate, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
            $speaker.SetOutputToWaveFile($wavePath, $format)
        } else {
            $speaker.SetOutputToWaveFile($wavePath)
        }
        $speaker.SpeakSsml([System.IO.File]::ReadAllText($xml.FullName))
        $speaker.SetOutputToNull()
        Write-Output $wavePath
    }
} finally { $speaker.Dispose() }
