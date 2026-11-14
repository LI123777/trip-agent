# Docker Desktop 安装脚本（需要管理员权限）
# 用法：右键 PowerShell「以管理员身份运行」，或在有 UAC 的会话中由 start 脚本调用
param(
    [string]$InstallerPath = (Join-Path $PSScriptRoot '..\..\DockerDesktopInstaller.exe'),
    [switch]$SkipWsl
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogPath = Join-Path $LogDir 'docker-install.log'
Start-Transcript -Path $LogPath -Append | Out-Null

try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw '需要管理员权限：请以管理员身份运行本脚本。'
    }

    if (-not (Test-Path $InstallerPath)) {
        throw "未找到安装包：$InstallerPath"
    }

    # 之前可能有一个卡住的 winget 安装进程（Delivery Optimization 下载卡住），先结束它
    Get-Process -Name winget -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
    $size = (Get-Item $InstallerPath).Length
    Write-Host "安装包：$InstallerPath（$([math]::Round($size/1MB,1)) MB）"
    $hash = (Get-FileHash $InstallerPath -Algorithm SHA256).Hash.ToLower()
    Write-Host "SHA256: $hash"
    $expected = 'a5e299131c9c53d60f3f752b162078945eb5faf6eedcf0be20a214c6e6cea444'
    if ($hash -ne $expected) {
        Write-Warning '安装包 SHA256 与 winget 清单不一致，继续前请确认来源。'
    }

    if (-not $SkipWsl) {
        Write-Host ''
        Write-Host '== 检查 WSL2 =='
        $wslExe = (Get-Command wsl.exe -ErrorAction SilentlyContinue).Source
        if (-not $wslExe) { $wslExe = 'wsl.exe' }
        $statusProcess = Start-Process -FilePath $wslExe -ArgumentList @('--status') -Wait -PassThru -WindowStyle Hidden
        if ($statusProcess.ExitCode -ne 0) {
            Write-Host 'WSL 未安装，尝试安装 WSL2（可能需要重启）...'
            $wslInstall = Start-Process -FilePath $wslExe -ArgumentList @('--install', '--no-distribution', '--web-download') -Wait -PassThru -NoNewWindow
            Write-Host "wsl --install exit=$($wslInstall.ExitCode)"
            if ($wslInstall.ExitCode -ne 0) {
                Write-Warning 'WSL 安装未成功；Docker Desktop 安装后可能需要手动启用 WSL2 并重启。'
            }
        } else {
            Write-Host 'WSL 已就绪'
        }
    }

    Write-Host ''
    Write-Host '== 安装 Docker Desktop（quiet / accept-license / wsl-2 backend）=='
    $installArgs = @('install', '--quiet', '--accept-license', '--backend=wsl-2', '--always-run-service')
    $process = Start-Process -FilePath $InstallerPath -ArgumentList $installArgs -Wait -PassThru
    Write-Host "Docker Desktop installer exit=$($process.ExitCode)"

    $dockerExe = 'C:\Program Files\Docker\Docker\resources\bin\docker.exe'
    if (Test-Path $dockerExe) {
        Write-Host 'Docker CLI 已安装'
    } else {
        Write-Warning '未找到 Docker CLI，请查看安装器日志。'
    }

    Write-Host ''
    Write-Host '== 完成 =='
    Write-Host '如果 WSL 安装提示重启，请重启 Windows 后再启动 Docker Desktop。'
    Write-Host '启动 Docker Desktop 后，运行 .\start.bat -Mode docker 验证。'
} catch {
    Write-Host "安装失败：$($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    Stop-Transcript | Out-Null
}
