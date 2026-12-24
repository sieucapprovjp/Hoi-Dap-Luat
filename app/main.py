import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.core.config import settings
from app.core.middleware import SecurityAndRateLimitMiddleware
from app.api.v1 import admin, ask, assess, embed, health, status as status_api

app = FastAPI(
    title="Rõ Luật - Nền tảng Tri thức Chính sách Thuế Hộ Kinh Doanh",
    description="Hệ thống xác định nghĩa vụ thuế tất định và hỏi đáp chính sách có trích dẫn pháp lý.",
    version=settings.RELEASE_ID,
)

# 1. Cấu hình CORS theo ALLOWED_ORIGINS.
# Không bật credentials cùng wildcard "*": trình duyệt sẽ chặn và đó cũng là
# bề mặt tấn công không cần thiết vì API không dùng cookie xác thực.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials="*" not in settings.ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
)

# 2. Cấu hình Bảo mật và Giới hạn số lượt (Rate Limiter & Spend Guard)
app.add_middleware(SecurityAndRateLimitMiddleware)

# 3. Đăng ký Routers API
app.include_router(health.router)
app.include_router(assess.router)
app.include_router(ask.router)
app.include_router(status_api.router)
app.include_router(embed.router)
app.include_router(admin.router)

# 4. Phục vụ Frontend static files nếu đã build (thư mục frontend/dist)
frontend_dist_path = Path(__file__).resolve().parent.parent / "frontend" / "dist"

if frontend_dist_path.exists() and (frontend_dist_path / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=str(frontend_dist_path / "assets")), name="static_assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        # Nếu yêu cầu file cụ thể trong dist
        file_path = frontend_dist_path / full_path
        if file_path.is_file():
            return FileResponse(file_path)
        # SPA fallback về index.html
        return FileResponse(frontend_dist_path / "index.html")
else:
    @app.get("/", include_in_schema=False)
    async def root_placeholder():
        return {
            "name": "Rõ Luật API",
            "version": settings.RELEASE_ID,
            "status": "ok",
            "health": "/v1/health",
            "docs": "/docs",
        }
