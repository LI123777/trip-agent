<#
.SYNOPSIS
智旅云图一键启动：优先 Docker，Docker 不可用时自动本地启动。

.EXAMPLE
  .\start.bat                 # 自动：有 Docker 用 Docker，否则本地
  .\start.bat -Mode docker    # 强制 Docker
  .\start.bat -Mode local     # 强制本地（conda + Vite）
  .\start.bat -NoBrowser      # 不自动打开浏览器
#>
param(
    [ValidateSet('auto', 'local', 'docker')]
    [string]$Mode = 'auto',
    [switch]$NoBrowser,
    [switch]$Reinstall
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$RunDir = Join-Path $Root '.run'
$LogDir = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $RunDir, $LogDir | Out-Null

$script:ComposeMode = $null
$script:StartedPids = @()

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Ok([string]$Message) {
    Write-Host "  [OK] $Message" -ForegroundColor Green
}

function Write-Warn([string]$Message) {
    Write-Host "  [!] $Message" -ForegroundColor Yellow
}

function Test-Http([string]$Url) {
    try {
        $request = [System.Net.HttpWebRequest]::Create($Url)
        $request.Timeout = 2000
        $request.ReadWriteTimeout = 2000
        $request.Proxy = $null
        $response = $request.GetResponse()
        $code = [int]$response.StatusCode
        $response.Close()
        return ($code -ge 200 -and $code -lt 500)
    } catch {
        return $false
    }
}

function Get-ListeningPid([int]$Port) {
    $connection = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($connection) { return [int]$connection.OwningProcess }
    return 0
}

function Wait-Http([string]$Url, [int]$Seconds, [string]$Name) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Http $Url) { return }
        Start-Sleep -Seconds 2
    }
    throw "$Name 在 ${Seconds}s 内未就绪：$Url"
}

function Test-PortInUse([int]$Port) {
    $connection = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return [bool]$connection
}

function Ensure-EnvFile {
    if (-not (Test-Path (Join-Path $Root '.env'))) {
        Copy-Item (Join-Path $Root '.env.example') (Join-Path $Root '.env')
        Write-Warn '未找到 .env，已从 .env.example 生成。'
        Write-Warn '请在 .env 里填写 LLM / 高德 / 和风天气的 Key；不填也能用 G3 快速模式。'
    }
}

function Get-PythonPath {
    $candidates = @()
    if ($env:TRIP_PYTHON) { $candidates += $env:TRIP_PYTHON }
    if ($env:CONDA_PREFIX) { $candidates += (Join-Path $env:CONDA_PREFIX 'python.exe') }
    $candidates += (Join-Path $env:USERPROFILE '.conda\envs\trip-agent\python.exe')
    $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCmd) { $candidates += $pythonCmd.Source }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) { return (Resolve-Path $candidate).Path }
    }
    throw '未找到 Python。请先安装 conda 环境 trip-agent，或设置环境变量 TRIP_PYTHON 指向 python.exe。'
}

function Get-NpmCommand {
    $npmCmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if ($npmCmd) { return $npmCmd.Source }
    $npm = Get-Command npm -ErrorAction SilentlyContinue
    if ($npm) { return $npm.Source }
    throw '未找到 npm，请先安装 Node.js 20+。'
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

function Detect-Compose {
    if (Get-Command docker -ErrorAction SilentlyContinue) {
        if (Test-NativeCommand 'docker' @('compose', 'version')) {
            $script:ComposeMode = 'plugin'
            return $true
        }
    }
    if (Get-Command docker-compose -ErrorAction SilentlyContinue) {
        $script:ComposeMode = 'legacy'
        return $true
    }
    return $false
}

function Invoke-Compose([string[]]$ComposeArgs) {
    if ($script:ComposeMode -eq 'plugin') {
        & docker compose @ComposeArgs
    } elseif ($script:ComposeMode -eq 'legacy') {
        & docker-compose @ComposeArgs
    } else {
        throw '未找到 docker compose / docker-compose。'
    }
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose 命令失败（exit $LASTEXITCODE）。"
    }
}

function Start-Detached([string]$Python, [string]$WorkingDir, [string[]]$Command, [string]$Stdout, [string]$Stderr) {
    $launcher = Join-Path $Root 'scripts\launch_detached.py'
    $launcherArgs = @($launcher, '--cwd', $WorkingDir, '--stdout', $Stdout, '--stderr', $Stderr, '--') + $Command
    $output = & $Python @launcherArgs
    if ($LASTEXITCODE -ne 0 -or -not $output) {
        throw "后台启动失败：$($Command -join ' ')"
    }
    return [int]($output | Select-Object -Last 1)
}

function Start-LocalBackend {
    $python = Get-PythonPath
    if (Test-Http 'http://127.0.0.1:8000/health') {
        Write-Ok '后端已在运行（8000）'
        return
    }
    if (Test-PortInUse 8000) {
        throw '端口 8000 已被其他程序占用。请先运行 .\stop.bat，或关闭占用程序。'
    }
    Write-Step '启动后端（conda + uvicorn）'
    $stdout = Join-Path $LogDir 'backend.log'
    $stderr = Join-Path $LogDir 'backend.err.log'
    $command = @($python, '-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', '8000')
    $processId = Start-Detached -Python $python -WorkingDir $Root -Command $command -Stdout $stdout -Stderr $stderr
    $script:StartedPids += $processId
    Set-Content -Path (Join-Path $RunDir 'backend.pid') -Value $processId -Encoding ASCII
    Wait-Http 'http://127.0.0.1:8000/health' 120 '后端'
    $listenerPid = Get-ListeningPid 8000
    if ($listenerPid -gt 0) {
        Set-Content -Path (Join-Path $RunDir 'backend.pid') -Value $listenerPid -Encoding ASCII
        $script:StartedPids += $listenerPid
    }
    Write-Ok "后端已启动：http://127.0.0.1:8000/docs"
}

function Start-LocalFrontend {
    $frontendDir = Join-Path $Root 'frontend'
    if (Test-Http 'http://127.0.0.1:5173/') {
        Write-Ok '前端已在运行（5173）'
        return
    }
    if (Test-PortInUse 5173) {
        throw '端口 5173 已被其他程序占用。请先运行 .\stop.bat，或关闭占用程序。'
    }
    $npm = Get-NpmCommand
    if ($Reinstall -or -not (Test-Path (Join-Path $frontendDir 'node_modules'))) {        Write-Step '安装前端依赖（npm install）'
        Push-Location $frontendDir
        try {
            & cmd.exe /c "npm install --no-audit --no-fund"
            if ($LASTEXITCODE -ne 0) { throw 'npm install 失败。' }
        } finally {
            Pop-Location
        }
    }
    Write-Step '启动前端（Vite dev server）'
    $stdout = Join-Path $LogDir 'frontend.log'
    $stderr = Join-Path $LogDir 'frontend.err.log'
    $python = Get-PythonPath
    $command = @('cmd.exe', '/c', 'npm run dev -- --host 127.0.0.1 --port 5173')
    $processId = Start-Detached -Python $python -WorkingDir $frontendDir -Command $command -Stdout $stdout -Stderr $stderr
    $script:StartedPids += $processId
    Set-Content -Path (Join-Path $RunDir 'frontend.pid') -Value $processId -Encoding ASCII
    Wait-Http 'http://127.0.0.1:5173/' 90 '前端'
    $listenerPid = Get-ListeningPid 5173
    if ($listenerPid -gt 0) {
        Set-Content -Path (Join-Path $RunDir 'frontend.pid') -Value $listenerPid -Encoding ASCII
        $script:StartedPids += $listenerPid
    }
    Write-Ok "前端已启动：http://127.0.0.1:5173"
}

function Start-Docker {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw '未安装 Docker。可安装 Docker Desktop 后重试，或运行 .\start.bat -Mode local 使用本地模式。'
    }
    if (-not (Test-NativeCommand 'docker' @('info'))) {
        throw 'Docker 已安装但 daemon 未运行。请先启动 Docker Desktop（或改用 .\start.bat -Mode local 本地启动）。'
    }
    if (-not (Detect-Compose)) {
        throw '未找到 docker compose。请升级 Docker Desktop（包含 Compose V2）。'
    }
    Write-Step '构建并启动 Docker 容器（首次构建可能需要几分钟）'
    Invoke-Compose @('up', '--build', '-d')
    Wait-Http 'http://127.0.0.1:8080/healthz' 240 '前端容器'
    Wait-Http 'http://127.0.0.1:8080/api/health' 120 '后端容器'
    Write-Ok 'Docker 容器已就绪：http://127.0.0.1:8080'
    Set-Content -Path (Join-Path $RunDir 'mode') -Value 'docker' -Encoding ASCII
}

function Show-Logs([string]$Name) {
    $stdout = Join-Path $LogDir "$Name.log"
    $stderr = Join-Path $LogDir "$Name.err.log"
    foreach ($file in @($stderr, $stdout)) {
        if (Test-Path $file) {
            Write-Host ""
            Write-Host "---- $file（最后 20 行）----" -ForegroundColor DarkGray
            Get-Content $file -Tail 20
        }
    }
}

try {
    Ensure-EnvFile

    if ($Mode -eq 'auto') {
        $hasDocker = $false
        if (Get-Command docker -ErrorAction SilentlyContinue) {
            $hasDocker = Test-NativeCommand 'docker' @('info')
        }
        $Mode = if ($hasDocker) { 'docker' } else { 'local' }
        Write-Host "检测到运行模式：$Mode" -ForegroundColor DarkGray
    }

    if ($Mode -eq 'docker') {
        Start-Docker
        $url = 'http://127.0.0.1:8080'
        $docs = 'http://127.0.0.1:8000/docs'
    } else {
        Start-LocalBackend
        Start-LocalFrontend
        Set-Content -Path (Join-Path $RunDir 'mode') -Value 'local' -Encoding ASCII
        $url = 'http://127.0.0.1:5173'
        $docs = 'http://127.0.0.1:8000/docs'
    }

    Write-Host ""
    Write-Host "========================================" -ForegroundColor Magenta
    Write-Host " 智旅云图已启动" -ForegroundColor Magenta
    Write-Host " 前端:     $url"
    Write-Host " API 文档: $docs"
    Write-Host " 停止:     .\stop.bat"
    Write-Host "========================================" -ForegroundColor Magenta

    if (-not $NoBrowser) {
        Start-Process $url
    }
} catch {
    Write-Host ""
    Write-Host "启动失败：$($_.Exception.Message)" -ForegroundColor Red
    if ($script:StartedPids.Count -gt 0) {
        Show-Logs 'backend'
        Show-Logs 'frontend'
    }
    foreach ($pidValue in $script:StartedPids) {
        & taskkill /PID $pidValue /T /F 2>$null | Out-Null
    }
    exit 1
}

exit 0

