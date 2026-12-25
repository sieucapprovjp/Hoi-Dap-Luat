# ==========================================
# Giai đoạn 1: Build Frontend (Node.js)
# ==========================================
FROM node:20-alpine AS frontend-builder

WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# ==========================================
# Giai đoạn 2: Runtime Backend (Python 3.12)
# ==========================================
FROM python:3.12-slim AS runner

# Đặt biến môi trường cho Python
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860

WORKDIR /app

# Cài đặt thư viện hệ thống: curl cho healthcheck, tesseract OCR tiếng Việt (M3 --ocr)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    tesseract-ocr \
    tesseract-ocr-vie \
    && rm -rf /var/lib/apt/lists/*

# Cài đặt dependencies Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Sao chép mã nguồn ứng dụng
COPY app/ ./app
COPY rules/ ./rules
COPY data/ ./data
COPY migrations/ ./migrations

# Sao chép bản build frontend từ giai đoạn 1 vào frontend/dist
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Tạo người dùng không phải root (non-root user)
RUN useradd -u 1000 -m -s /bin/bash appuser && \
    chown -R appuser:appuser /app

USER appuser

# Cổng mặc định cho Hugging Face Space Docker
EXPOSE 7860

# Chạy ứng dụng bằng uvicorn
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
