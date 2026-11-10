# 一键启动三容器，并打印前端与 API 文档地址
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "已生成 .env，请填写 DEEPSEEK_API_KEY / EMBEDDING_API_KEY 后重新运行"
    exit 0
}

docker compose up --build -d
Start-Sleep -Seconds 2
Write-Host ""
Write-Host "前端:      http://localhost:8080"
Write-Host "API 文档:  http://localhost:8000/docs"
