"""测试默认关闭实时外部查询（高德/携程/MCP），保证单测离线、快、可复现。

需要测实时 provider 的用例可以显式 monkeypatch settings 或环境变量并 clear_cache()。
"""
import os

os.environ.setdefault("COST_REALTIME", "0")
os.environ.setdefault("TRAVEL_MCP_CMD", "")
os.environ.setdefault("RAILWAY_MCP_CMD", "")
os.environ.setdefault("HOTEL_MCP_CMD", "")
os.environ.setdefault("TICKET_MCP_CMD", "")
os.environ.setdefault("USE_LIVE_TRAVEL_MCP", "0")
os.environ.setdefault("CTRIP_HOTEL_API_URL", "")
os.environ.setdefault("CTRIP_HOTEL_API_KEY", "")
os.environ.setdefault("ONLINE_CITY_DATA", "0")  # 单测不触发全国城市的按需在线抓取
os.environ.setdefault("TICKET_WEB_SEARCH", "0")  # 单测不触发百炼联网核价
