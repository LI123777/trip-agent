param(
    [ValidateSet('auto', 'local', 'docker')]
    [string]$Mode = 'auto'
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$RunDir = Join-Path $Root '.run'

function Get-RunMode {
    $modeFile = Join-Path $RunDir 'mode'
    if (Test-Path $modeFile) { return (Get-Content $modeFile -Raw).Trim() }
    return ''
}

function Test-NativeCommand([string]$FilePath, [string[]]$ArgumentList) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $FilePath @ArgumentList 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $prev
    }
}

function Stop-ProcessTree([int]$PidValue) {
    if (-not (Test-NativeCommand 'taskkill' @('/PID', "$PidValue", '/T', '/F'))) {
        Stop-Process -Id $PidValue -Force -ErrorAction SilentlyContinue
    }
}

$currentMode = Get-RunMode
if ($Mode -eq 'auto') {
    if ($currentMode) {
        $Mode = $currentMode
    } elseif (Get-Command docker -ErrorAction SilentlyContinue) {
        $prev = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $containers = (& docker ps --format '{{.Names}}' 2>$null)
        $ErrorActionPreference = $prev
        if ($LASTEXITCODE -eq 0 -and ($containers | Select-String 'trip-')) {
            $Mode = 'docker'
        } else {
            $Mode = 'local'
        }
    } else {
        $Mode = 'local'
    }
}

Write-Host "==> 停止模式：$Mode" -ForegroundColor Cyan

if ($Mode -eq 'docker') {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Write-Host '未找到 docker，无法停止 Docker 模式。' -ForegroundColor Yellow
        exit 1
    }
    if (Test-NativeCommand 'docker' @('compose', 'version')) {
        & docker compose down
    } elseif (Get-Command docker-compose -ErrorAction SilentlyContinue) {
        & docker-compose down
    } else {
        throw '未找到 docker compose。'
    }
    Write-Host 'Docker 容器已停止。' -ForegroundColor Green
} else {
    $stopped = 0
    foreach ($name in @('frontend', 'backend')) {
        $pidFile = Join-Path $RunDir "$name.pid"
        if (Test-Path $pidFile) {
            $pidValue = (Get-Content $pidFile -Raw).Trim()
            if ($pidValue -match '^\d+$') {
                Stop-ProcessTree ([int]$pidValue)
                Write-Host "已停止 $name（PID $pidValue）" -ForegroundColor Green
                $stopped++
            }
            Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
        }
    }
    if ($stopped -eq 0) {
        Write-Host '没有找到由 start.bat 启动的进程；如果端口仍被占用，请手动关闭对应程序。' -ForegroundColor Yellow
    }
}

Remove-Item (Join-Path $RunDir 'mode') -Force -ErrorAction SilentlyContinue
