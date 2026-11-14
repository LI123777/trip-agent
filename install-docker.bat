@echo off
setlocal
rem Docker Desktop 安装入口：右键“以管理员身份运行”，或双击后确认 UAC
net session >nul 2>&1
if errorlevel 1 (
    echo 正在请求管理员权限，请在 UAC 窗口点击“是”...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

set "INSTALLER=%~dp0..\DockerDesktopInstaller.exe"
if not exist "%INSTALLER%" set "INSTALLER=%USERPROFILE%\Downloads\DockerDesktopInstaller.exe"
if not exist "%INSTALLER%" (
    echo 未找到 DockerDesktopInstaller.exe。
    echo 请把安装包放到 %~dp0..\DockerDesktopInstaller.exe，或修改本脚本路径。
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install_docker_windows.ps1" -InstallerPath "%INSTALLER%"
pause
