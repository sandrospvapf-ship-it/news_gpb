[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $projectRoot ".venv\Scripts\pythonw.exe"
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
$executable = if (Test-Path -LiteralPath $pythonw) { $pythonw } else { $python }

if (-not (Test-Path -LiteralPath $executable)) {
    throw "Python do ambiente virtual nao encontrado: $executable"
}

Start-Process -FilePath $executable `
    -ArgumentList @("-m", "services.supervisor_service") `
    -WorkingDirectory $projectRoot `
    -WindowStyle Hidden

Write-Output "Supervisor do Monitor de Noticias iniciado."
