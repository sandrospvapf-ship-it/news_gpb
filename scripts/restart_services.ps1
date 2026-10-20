[CmdletBinding()]
param(
    [int]$StreamlitPort = 8502,
    [int]$DynamicPort = 8600,
    [switch]$Scheduled
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
$logDirectory = Join-Path $projectRoot "logs"
$restartLog = Join-Path $logDirectory "services_restart.log"

New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null

function Write-RestartLog {
    param([string]$Message)
    $line = "{0} | {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Add-Content -LiteralPath $restartLog -Value $line -Encoding UTF8
}

function Get-EnvValue {
    param([string]$Name)
    $envPath = Join-Path $projectRoot ".env"
    if (-not (Test-Path -LiteralPath $envPath)) { return $null }
    $line = Get-Content -LiteralPath $envPath | Where-Object {
        $_ -match "^$([regex]::Escape($Name))="
    } | Select-Object -Last 1
    if (-not $line) { return $null }
    return ($line -split "=", 2)[1].Trim()
}

function Get-ListeningProcessIds {
    param([int[]]$Ports)

    $processIds = foreach ($port in $Ports) {
        Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty OwningProcess
    }

    $processIds | Where-Object { $_ -and $_ -ne 4 } | Sort-Object -Unique
}

function Wait-ForHttp {
    param(
        [string]$Url,
        [int]$TimeoutSeconds = 45
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
            if ([int]$response.StatusCode -ge 200 -and [int]$response.StatusCode -lt 400) {
                return $true
            }
        }
        catch {
            Start-Sleep -Seconds 2
        }
    } while ((Get-Date) -lt $deadline)

    return $false
}

try {
    if ($Scheduled) {
        $enabled = Get-EnvValue -Name "SERVICES_RESTART_ENABLED"
        if ($enabled -and $enabled.ToLowerInvariant() -notin @("1", "true", "yes", "sim", "s")) {
            Write-RestartLog "Reinicio programado desativado na pagina de agendamento."
            exit 0
        }
    }

    Write-RestartLog "Inicio do reinicio programado."

    if (-not (Test-Path -LiteralPath $pythonPath)) {
        throw "Python do ambiente virtual nao encontrado: $pythonPath"
    }

    $processIds = @(Get-ListeningProcessIds -Ports @($StreamlitPort, $DynamicPort))
    foreach ($processId in $processIds) {
        Write-RestartLog "Encerrando PID $processId."
        Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
    }

    $deadline = (Get-Date).AddSeconds(20)
    do {
        $remaining = @(Get-ListeningProcessIds -Ports @($StreamlitPort, $DynamicPort))
        if ($remaining.Count -eq 0) { break }
        Start-Sleep -Seconds 1
    } while ((Get-Date) -lt $deadline)

    if ($remaining.Count -gt 0) {
        throw "As portas continuaram ocupadas pelos PIDs: $($remaining -join ', ')."
    }

    Start-Process -FilePath $pythonPath `
        -ArgumentList @("-m", "streamlit", "run", "ui/streamlit_app.py", "--server.port", "$StreamlitPort", "--server.headless", "true") `
        -WorkingDirectory $projectRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $logDirectory "streamlit_$StreamlitPort.out.log") `
        -RedirectStandardError (Join-Path $logDirectory "streamlit_$StreamlitPort.err.log")

    Start-Process -FilePath $pythonPath `
        -ArgumentList @("-u", "-m", "ui.revisadas_server") `
        -WorkingDirectory $projectRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $logDirectory "revisadas_server.out.log") `
        -RedirectStandardError (Join-Path $logDirectory "revisadas_server.err.log")

    $streamlitHealthy = Wait-ForHttp -Url "http://127.0.0.1:$StreamlitPort/_stcore/health"
    $dynamicHealthy = Wait-ForHttp -Url "http://127.0.0.1:$DynamicPort/noticias-revisadas"

    if (-not $streamlitHealthy -or -not $dynamicHealthy) {
        throw "Falha na verificacao: Streamlit=$streamlitHealthy; PaginaDinamica=$dynamicHealthy."
    }

    Write-RestartLog "Reinicio concluido: Streamlit=$StreamlitPort; PaginaDinamica=$DynamicPort."
    exit 0
}
catch {
    Write-RestartLog "ERRO: $($_.Exception.Message)"
    exit 1
}
