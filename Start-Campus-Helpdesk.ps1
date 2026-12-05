$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
Set-Location -LiteralPath $projectRoot

function Read-ProjectSetting([string]$name, [string]$defaultValue) {
    $envFile = Join-Path $projectRoot '.env'
    if (Test-Path -LiteralPath $envFile) {
        $line = Get-Content -LiteralPath $envFile | Where-Object { $_ -match "^\s*$([regex]::Escape($name))\s*=" } | Select-Object -Last 1
        if ($line) { return (($line -split '=', 2)[1]).Trim().Trim('"').Trim("'") }
    }
    return $defaultValue
}

function Test-ResponseText([string]$url, [string]$marker) {
    try {
        $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3
        return $response.StatusCode -eq 200 -and (-not $marker -or $response.Content.Contains($marker))
    } catch { return $false }
}

function Wait-ResponseText([string]$name, [string]$url, [string]$marker) {
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if (Test-ResponseText $url $marker) { Write-Host "$name is ready." -ForegroundColor Green; return }
        Start-Sleep -Seconds 1
    }
    throw "$name did not become ready at $url. Check its process output and port configuration."
}

function Ensure-HelpdeskService([string]$name, [string]$url, [string]$marker, [string[]]$arguments) {
    if (Test-ResponseText $url $marker) { Write-Host "$name is already running." -ForegroundColor Green; return }
    $port = ([uri]$url).Port
    $listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($listener) { throw "Port $port is used by a different app. Close that app before starting Campus Atlas." }
    Start-Process -FilePath $script:pythonPath -ArgumentList $arguments -WorkingDirectory $projectRoot -WindowStyle Hidden | Out-Null
    Wait-ResponseText $name $url $marker
}

$localPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
$parentPython = Join-Path (Split-Path -Parent $projectRoot) '.venv\Scripts\python.exe'
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath $localPython) { $script:pythonPath = $localPython }
elseif (Test-Path -LiteralPath $parentPython) { $script:pythonPath = $parentPython }
elseif ($pythonCommand) { $script:pythonPath = $pythonCommand.Source }
else { throw 'Python was not found. Install Python 3.11+ and follow the setup steps in README.md.' }

& $script:pythonPath -c 'import streamlit, fastapi, langgraph, crewai, requests' 2>$null
if ($LASTEXITCODE -ne 0) { throw 'Dependencies are missing. Run python -m pip install -r requirements.txt in this folder.' }

$ollamaBase = (Read-ProjectSetting 'OLLAMA_BASE_URL' 'http://localhost:11434').TrimEnd('/')
$ollamaTags = "$ollamaBase/api/tags"
try { $models = (Invoke-RestMethod -Uri $ollamaTags -TimeoutSec 3).models }
catch {
    $ollamaPath = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    $ollamaCommand = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($ollamaCommand) { $ollamaPath = $ollamaCommand.Source }
    if (-not (Test-Path -LiteralPath $ollamaPath)) { throw 'Ollama is unavailable. Install Ollama, then run ollama pull qwen2.5-coder:3b.' }
    Start-Process -FilePath $ollamaPath -ArgumentList 'serve' -WorkingDirectory $projectRoot -WindowStyle Hidden | Out-Null
    Wait-ResponseText 'Ollama' $ollamaTags 'models'
    $models = (Invoke-RestMethod -Uri $ollamaTags -TimeoutSec 5).models
}

$provider = Read-ProjectSetting 'LLM_PROVIDER' 'ollama'
$modelName = (Read-ProjectSetting 'LLM_MODEL' 'ollama/qwen2.5-coder:3b') -replace '^ollama/', ''
if ($provider -eq 'ollama' -and -not ($models | Where-Object { $_.name -eq $modelName })) {
    throw "Ollama model '$modelName' is missing. Run: ollama pull $modelName"
}

Ensure-HelpdeskService 'FastAPI' 'http://localhost:8000/health' 'fresh-campus-helpdesk' @('-m','uvicorn','app.api:app','--host','0.0.0.0','--port','8000')
Ensure-HelpdeskService 'A2A policy specialist' 'http://localhost:8001/.well-known/agent-card.json' 'Campus Atlas Policy Specialist' @('-m','app.a2a_specialist')
Ensure-HelpdeskService 'Streamlit frontend' 'http://localhost:8501/' '' @('-m','streamlit','run','app/ui.py','--server.port','8501','--server.headless','true','--browser.gatherUsageStats','false')

Write-Host 'Campus Atlas is ready: http://localhost:8501/' -ForegroundColor Cyan
Start-Process 'http://localhost:8501/'
