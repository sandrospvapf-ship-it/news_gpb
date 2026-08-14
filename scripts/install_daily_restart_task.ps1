[CmdletBinding()]
param(
    [string]$TaskName = "MonitorNoticias-ReiniciarServicos",
    [string]$DailyTime = "02:00"
)

$ErrorActionPreference = "Stop"
$restartScript = Join-Path $PSScriptRoot "restart_services.ps1"

if (-not (Test-Path -LiteralPath $restartScript)) {
    throw "Script de reinicio nao encontrado: $restartScript"
}

$powershellPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$restartScript`""
$action = New-ScheduledTaskAction -Execute $powershellPath -Argument $arguments
$trigger = New-ScheduledTaskTrigger -Daily -At $DailyTime
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Reinicia diariamente o Streamlit e a pagina dinamica do Monitor de Noticias." `
    -Force | Out-Null

Write-Output "Tarefa '$TaskName' configurada diariamente as $DailyTime."
