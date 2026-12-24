Write-Host "Khởi chạy máy chủ phát triển Rõ Luật..." -ForegroundColor Cyan
.\.venv\Scripts\uvicorn app.main:app --reload --host 127.0.0.1 --port 7860
