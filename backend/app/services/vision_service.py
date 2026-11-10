"""多模态受理服务：上传截图 -> 结构化 request。"""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import UploadFile

from app.config import DATA_DIR
from app.core.errors import AppError
from app.intake.vision import extract_from_images

MAX_BYTES = 5 * 1024 * 1024
ALLOWED_MIME = {"image/png", "image/jpeg", "image/webp"}
IMAGE_DIR = DATA_DIR / "vision" / "images"


class VisionService:
    async def intake(self, file: UploadFile) -> dict:
        content = await file.read()
        if not content:
            raise AppError(400, "EMPTY_FILE", "上传文件为空")
        if len(content) > MAX_BYTES:
            raise AppError(413, "FILE_TOO_LARGE", "截图需小于 5MB")
        mime = file.content_type or "application/octet-stream"
        suffix = Path(file.filename or "").suffix.lower() or ".png"
        if mime not in ALLOWED_MIME and suffix not in (".png", ".jpg", ".jpeg", ".webp"):
            raise AppError(415, "UNSUPPORTED_IMAGE", f"不支持的图片类型：{mime}")

        IMAGE_DIR.mkdir(parents=True, exist_ok=True)
        path = IMAGE_DIR / f"{uuid.uuid4().hex}{suffix if suffix in ('.png', '.jpg', '.jpeg', '.webp') else '.png'}"
        path.write_bytes(content)
        result = await extract_from_images([path])
        result["image_path"] = str(path)
        return result


def get_vision_service() -> VisionService:
    return VisionService()
