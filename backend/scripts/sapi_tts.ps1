param([Parameter(Mandatory=$true)][string]$OutPath,[Parameter(Mandatory=$true)][string]$TextPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$text = [System.IO.File]::ReadAllText($TextPath, [System.Text.Encoding]::UTF8)
try {
  $synth.Rate = 0
  $synth.Volume = 100
  $synth.SetOutputToWaveFile($OutPath)
  $synth.Speak($text)
} finally { $synth.Dispose() }
