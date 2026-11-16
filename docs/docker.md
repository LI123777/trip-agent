# Docker 部署与一键启动

## 安装 Docker Desktop（如果没有装）

Docker Desktop 安装需要管理员权限（UAC）。项目根目录已提供 `install-docker.bat`：

1. 双击 `install-docker.bat`；
2. 在 UAC 窗口点击“是”；
3. 脚本会调用 `scripts/install_docker_windows.ps1` 安装 Docker Desktop，并尝试安装 WSL2；
4. 如果提示重启 Windows，重启后打开 Docker Desktop，等待 Engine 启动，再运行 `.\start.bat -Mode docker`。

安装包默认路径：`D:\agent_program\DockerDesktopInstaller.exe`（也可放到 `%USERPROFILE%\Downloads`）。
本机当前未安装 Docker Desktop，Docker 模式配置已就绪；安装完成后即可构建运行。

## 一键启动（Windows 推荐）

项目根目录双击 `start.bat`（或在 PowerShell 执行 `.\start.ps1`）：

- 自动检测 Docker：Docker Desktop 已启动时走 **Docker 模式**，否则退回 **本地模式**（conda + Vite）；
- 首次运行缺少 `.env` 时会从 `.env.example` 自动复制；
- 启动完成后自动打开浏览器；
- 停止：双击 `stop.bat`（或 `.\stop.ps1`）。

```powershell
.\start.bat                    # 自动选择
.\start.bat -Mode docker       # 强制 Docker
.\start.bat -Mode local        # 强制本地（无需 Docker）
.\start.bat -NoBrowser         # 不自动打开浏览器
.\start.bat -Reinstall         # 重装前端依赖
.\stop.bat                     # 停止
```

启动地址：

| 模式 | 前端 | API 文档 |
|---|---|---|
| Docker | http://127.0.0.1:8080 | http://127.0.0.1:8000/docs |
| 本地 | http://127.0.0.1:5173 | http://127.0.0.1:8000/docs |

本地模式日志：`logs/backend.log`、`logs/backend.err.log`、`logs/frontend.log`、`logs/frontend.err.log`；
PID 文件：`.run/*.pid`（已被 `.gitignore` 忽略）。

## Docker Compose

```powershell
# 前置：Docker Desktop 已启动
copy .env.example .env   # 首次；按需填写 LLM/高德/和风天气 Key
docker compose up --build -d
docker compose ps
docker compose logs -f backend
docker compose down
```

服务：

| 服务 | 端口 | 说明 |
|---|---|---|
| `frontend` | 8080 -> 80 | Vite 构建产物 + nginx；`/api/` 反代 `backend:8000` |
| `backend` | 8000 -> 8000 | FastAPI/Uvicorn；8 类校验 + G3/G2/Agent 引擎 |
| `redis` | 内部 6379 | 缓存；不可用时后端自动降级 |

### 镜像与数据

- `backend/Dockerfile`：`python:3.12-slim`，安装 `requirements.txt`，复制 `app/` 与基础 `data/`；
  `HEALTHCHECK` 访问 `/health`；
- `frontend/Dockerfile`：`node:22-alpine` 构建，`nginx:1.27-alpine` 托管，`/healthz` 健康检查；
- `frontend/nginx.conf`：`/api/` 反代（Agent 长请求超时 300s）、SPA fallback、静态资源缓存；
- 持久化：
  - `./backend/data:/app/data`：POI/酒店/攻略/Chroma/`app.db`；
  - `./backend/results:/app/results`：trace、截图、导出产物；
  - `redis-data`：Redis AOF 卷。

首次在干净机器上运行前，需要准备 `backend/data`（仓库已带 POI/酒店/攻略；交通矩阵/Chroma 可按需重建）：

```powershell
python backend/scripts/build_all_cities.py
python backend/scripts/ingest_guides.py
```

若没有 `backend/data/chroma`，RAG 会自动降级为词法检索，不影响启动。

### 环境变量

Compose 读取根目录 `.env`；关键变量：

- `LLM_API_KEY / LLM_BASE_URL / LLM_MODEL`：G2/Agent 模式；
- `AMAP_API_KEY`：POI/酒店/地图；
- `QWEATHER_HOST / QWEATHER_API_KEY`：天气；
- `EMBEDDING_API_KEY / EMBEDDING_MODEL`：Chroma 向量检索。

不填 Key 仍可启动并使用 G3 快速规划；G2/Agent/天气/在线城市会给出降级或可读错误。

### 健康检查

```text
GET http://127.0.0.1:8080/healthz   # nginx
GET http://127.0.0.1:8080/api/health # 经 nginx 到后端
GET http://127.0.0.1:8000/health     # 后端直连
```

### 常见问题

- **8080 / 8000 被占用**：停止占用进程，或改 `docker-compose.yaml` 的 host 端口；
- **Docker daemon 未运行**：启动 Docker Desktop 后执行 `.\start.bat -Mode docker`；
- **首次构建很慢**：backend 要安装 OR-Tools/Chroma 等依赖，属正常；
- **Agent 请求超时**：nginx 已设 300s；若仍超时检查模型网络；
- **数据为空**：确认 `backend/data` 已挂载，或进入 backend 容器执行数据构建脚本。

### 国内网络 / Docker Hub 镜像加速

如果 `docker compose up` 报 `registry-1.docker.io` 连接超时，在
`C:\Users\<用户名>\.docker\daemon.json` 增加：

```json
{
  "registry-mirrors": [
    "https://docker.m.daocloud.io",
    "https://docker.1ms.run",
    "https://docker.1panel.live"
  ]
}
```

保存后在 Docker Desktop 里 Restart，或退出/重启 Docker Desktop；`docker info` 的
`RegistryConfig.Mirrors` 应能看到这些地址。本项目已用上述镜像完成
`redis:7-alpine`、`python:3.12-slim`、`node:22-alpine`、`nginx:1.27-alpine` 的拉取与构建。

> 实测环境：Windows 11 + WSL2 + Docker Desktop 29.9.3 / Compose v5.7.0；
> 已验证 `docker compose up --build -d`、三个容器 healthy、前端 8080 / API 8000、
> 通过 `/api/trip/generate?engine=g3` 生成行程均正常。首次构建约 4–6 分钟。


