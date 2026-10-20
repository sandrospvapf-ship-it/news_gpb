[CmdletBinding()]
param([string]$ShortcutName = "MonitorNoticias-Supervisor.lnk")

$ErrorActionPreference = "Stop"
$startScript = Join-Path $PSScriptRoot "start_supervisor.ps1"
$startupDirectory = [Environment]::GetFolderPath("Startup")
$shortcutPath = Join-Path $startupDirectory $ShortcutName
$powershellPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"

if (-not (Test-Path -LiteralPath $startScript)) {
    throw "Inicializador do supervisor nao encontrado: $startScript"
}

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $powershellPath
$shortcut.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$startScript`""
$shortcut.WorkingDirectory = Split-Path -Parent $PSScriptRoot
$shortcut.WindowStyle = 7
$shortcut.Description = "Inicia o supervisor do Monitor de Noticias"
$shortcut.Save()

Write-Output "Inicializacao automatica configurada em: $shortcutPath"
