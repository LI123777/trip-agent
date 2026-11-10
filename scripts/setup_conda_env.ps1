# Create / verify the project's conda environment (name: trip-agent).
# Usage (from trip-agent root):
#   powershell -ExecutionPolicy Bypass -File .\scripts\setup_conda_env.ps1
# Force recreate:
#   powershell -ExecutionPolicy Bypass -File .\scripts\setup_conda_env.ps1 -ForceRecreate
# NOTE: English-only messages (Windows PowerShell 5.1 reads non-BOM UTF-8 as ANSI).
param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path,
    [string]$EnvName = 'trip-agent',
    [switch]$ForceRecreate
)

$ErrorActionPreference = 'Stop'
$mirror = 'https://pypi.tuna.tsinghua.edu.cn/simple'
$req = Join-Path $ProjectRoot 'backend\requirements.txt'
$tests = Join-Path $ProjectRoot 'backend\tests'

function Get-CondaEnvPython {
    param([string]$Name)
    $json = conda env list --json 2>$null | ConvertFrom-Json
    foreach ($envPath in $json.envs) {
        if ((Split-Path $envPath -Leaf) -eq $Name) {
            $candidate = Join-Path $envPath 'python.exe'
            if (Test-Path -LiteralPath $candidate) { return $candidate }
        }
    }
    return $null
}

function Test-Deps {
    param([string]$Py)
    & $Py -c "import requests, httpx, openai, ortools, langgraph, chromadb, fastapi, sqlalchemy, matplotlib" 2>$null
    return ($LASTEXITCODE -eq 0)
}

Write-Host "Project root : $ProjectRoot"
Write-Host "Conda env    : $EnvName"

if ($ForceRecreate) {
    $existing = Get-CondaEnvPython -Name $EnvName
    if ($existing) {
        Write-Host '[-] ForceRecreate: removing existing conda env...'
        conda env remove -y -n $EnvName
    }
}

$condaPy = Get-CondaEnvPython -Name $EnvName
if (-not $condaPy) {
    Write-Host '[+] creating conda env (python=3.12)...'
    conda create -y -n $EnvName python=3.12
    $condaPy = Get-CondaEnvPython -Name $EnvName
    if (-not $condaPy) { throw "conda env '$EnvName' not found after create" }
} else {
    Write-Host "[=] conda env already exists: $condaPy"
}

if (Test-Deps -Py $condaPy) {
    Write-Host '[OK] dependencies are complete, skip install'
} else {
    Write-Host '[+] installing Python dependencies...'
    $hasUv = $false
    try {
        $basePython = (Get-Command python -ErrorAction Stop).Source
        & $basePython -m uv --version *> $null
        $hasUv = $true
    } catch {
        $hasUv = $false
    }
    if ($hasUv) {
        $env:UV_INDEX_URL = $mirror
        & $basePython -m uv pip install --python $condaPy -r $req --link-mode copy --no-progress
    } else {
        & $condaPy -m pip install -r $req -i $mirror --disable-pip-version-check
    }
}

Write-Host '[+] verifying dependencies...'
if (-not (Test-Deps -Py $condaPy)) {
    throw 'dependency check failed, see install log above'
}
& $condaPy -c "import sys; print('conda python:', sys.executable); print('version     :', sys.version.split()[0])"

Write-Host '[+] running backend tests...'
Push-Location (Join-Path $ProjectRoot 'backend')
try {
    & $condaPy -m pytest tests -q
    $testExit = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($testExit -ne 0) {
    throw "backend tests failed (exit code $testExit)"
}

Write-Host ''
Write-Host '[OK] conda environment ready. Activate with:'
Write-Host "  conda activate $EnvName"
Write-Host "  python -m pytest backend\tests -q"
