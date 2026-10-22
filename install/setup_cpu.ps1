param(
    [string]$Distribution = "Ubuntu-24.04",
    [ValidateSet("both", "asr", "diarization")][string]$Component = "both",
    [switch]$DryRun
)
& (Join-Path $PSScriptRoot "setup_wsl.ps1") -Mode cpu -Distribution $Distribution -Component $Component -DryRun:$DryRun
exit $LASTEXITCODE
