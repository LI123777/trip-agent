"""全局配置：所有环境变量集中在这里。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
RESULTS_DIR = BACKEND_DIR / "results"
FIXTURES_DIR = DATA_DIR / "fixtures"
PROMPTS_DIR = Path(__file__).resolve().parent / "llm" / "prompts"

# 根目录 .env（docker compose 也在根目录读它）
load_dotenv(PROJECT_DIR / ".env")


def _abs_path(raw: str, base: Path = PROJECT_DIR) -> str:
    """相对路径统一按项目根解析，避免从不同 cwd 启动时索引写到错误位置。"""
    path = Path(raw)
    return str(path if path.is_absolute() else (base / path).resolve())


def _sqlite_url(raw: str) -> str:
    prefix = "sqlite:///"
    if raw.startswith(prefix):
        relative = raw[len(prefix):]
        if relative and not Path(relative).is_absolute():
            return prefix + _abs_path(relative)
    return raw


@dataclass(frozen=True)
class Settings:
    # LLM 可用任意 OpenAI 兼容服务：默认 DeepSeek V4.1-Flash-1017（原生视觉），也兼容智谱 GLM / 通义千问等
    model_name: str = field(
        default_factory=lambda: os.getenv("LLM_MODEL") or os.getenv("MODEL_NAME", "deepseek-v4.1-flash-1017")
    )
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY", ""))
    llm_base_url: str = field(
        default_factory=lambda: os.getenv("LLM_BASE_URL") or os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    )
    vision_model: str = field(default_factory=lambda: os.getenv("VISION_MODEL", ""))
    thinking_mode: str = field(default_factory=lambda: os.getenv("THINKING_MODE", "disabled"))
    deepseek_api_key: str = field(default_factory=lambda: os.getenv("DEEPSEEK_API_KEY", ""))
    deepseek_base_url: str = field(default_factory=lambda: os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))

    embedding_api_key: str = field(
        default_factory=lambda: os.getenv("EMBEDDING_API_KEY") or os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY", "")
    )
    embedding_base_url: str = field(
        default_factory=lambda: os.getenv("EMBEDDING_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    )
    embedding_model: str = field(default_factory=lambda: os.getenv("EMBEDDING_MODEL", "text-embedding-v4"))
    rerank_api_key: str = field(
        default_factory=lambda: os.getenv("RERANK_API_KEY")
        or os.getenv("EMBEDDING_API_KEY")
        or os.getenv("LLM_API_KEY")
        or os.getenv("DEEPSEEK_API_KEY", "")
    )
    rerank_base_url: str = field(
        default_factory=lambda: os.getenv("RERANK_BASE_URL")
        or os.getenv("EMBEDDING_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    )
    rerank_model: str = field(default_factory=lambda: os.getenv("RERANK_MODEL", "qwen3-rerank"))
    rerank_enabled: bool = field(
        default_factory=lambda: os.getenv("RERANK_ENABLED", "1").lower() not in ("0", "false", "no", "off")
    )
    rag_llm_rewrite: bool = field(
        default_factory=lambda: os.getenv("RAG_LLM_REWRITE", "0").lower() in ("1", "true", "yes", "on")
    )
    judge_api_key: str = field(
        default_factory=lambda: os.getenv("JUDGE_API_KEY") or os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY", "")
    )
    judge_base_url: str = field(
        default_factory=lambda: os.getenv("JUDGE_BASE_URL")
        or os.getenv("LLM_BASE_URL")
        or os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    )
    judge_model: str = field(
        default_factory=lambda: os.getenv("JUDGE_MODEL")
        or os.getenv("LLM_MODEL")
        or os.getenv("MODEL_NAME", "deepseek-v4.1-flash-1017")
    )

    redis_url: str = field(default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    database_url: str = field(
        default_factory=lambda: _sqlite_url(os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'app.db'}"))
    )
    chroma_dir: str = field(default_factory=lambda: _abs_path(os.getenv("CHROMA_DIR", str(DATA_DIR / "chroma"))))
    amap_api_key: str = field(default_factory=lambda: os.getenv("AMAP_API_KEY", ""))
    qweather_host: str = field(default_factory=lambda: os.getenv("QWEATHER_HOST", ""))
    qweather_api_key: str = field(default_factory=lambda: os.getenv("QWEATHER_API_KEY", ""))
    prompt_version: str = field(default_factory=lambda: os.getenv("PROMPT_VERSION", "v1"))

    # 实时价格/路费 provider（可选；不配置则自动用高德路径/估算降级）
    cost_realtime: bool = field(default_factory=lambda: os.getenv("COST_REALTIME", "1").lower() not in ("0", "false", "no"))
    ctrip_hotel_api_url: str = field(default_factory=lambda: os.getenv("CTRIP_HOTEL_API_URL", ""))
    ctrip_hotel_api_key: str = field(default_factory=lambda: os.getenv("CTRIP_HOTEL_API_KEY", ""))
    travel_mcp_cmd: str = field(default_factory=lambda: os.getenv("TRAVEL_MCP_CMD", ""))
    railway_mcp_cmd: str = field(default_factory=lambda: os.getenv("RAILWAY_MCP_CMD", ""))
    hotel_mcp_cmd: str = field(default_factory=lambda: os.getenv("HOTEL_MCP_CMD") or os.getenv("CTRIP_MCP_CMD", ""))
    ticket_mcp_cmd: str = field(default_factory=lambda: os.getenv("TICKET_MCP_CMD", ""))
    travel_mcp_tool: str = field(default_factory=lambda: os.getenv("TRAVEL_MCP_TOOL", "travel_cost"))
    hotel_mcp_tool: str = field(default_factory=lambda: os.getenv("HOTEL_MCP_TOOL", "search_hotels"))
    ticket_mcp_tool: str = field(default_factory=lambda: os.getenv("TICKET_MCP_TOOL", "query_spot_tickets"))
    use_live_travel_mcp: bool = field(
        default_factory=lambda: os.getenv("USE_LIVE_TRAVEL_MCP", "1").lower() not in ("0", "false", "no", "off")
    )
    ticket_web_search: bool = field(
        default_factory=lambda: os.getenv("TICKET_WEB_SEARCH", "0").lower() in ("1", "true", "yes", "on")
    )
    ticket_search_model: str = field(default_factory=lambda: os.getenv("TICKET_SEARCH_MODEL", "qwen-plus"))
    mcp_timeout_sec: float = field(default_factory=lambda: float(os.getenv("MCP_TIMEOUT_SEC", "10")))
    agent_mcp_servers: str = field(default_factory=lambda: os.getenv("AGENT_MCP_SERVERS", ""))
    agent_enable_demo_mcp: bool = field(
        default_factory=lambda: os.getenv("AGENT_ENABLE_DEMO_MCP", "0").lower() in ("1", "true", "yes", "on")
    )
    agent_enable_live_mcp: bool = field(
        default_factory=lambda: os.getenv("AGENT_ENABLE_LIVE_MCP", "0").lower() in ("1", "true", "yes", "on")
    )
    rate_limit_rpm: int = field(default_factory=lambda: max(0, int(os.getenv("RATE_LIMIT_RPM", "0"))))


settings = Settings()
