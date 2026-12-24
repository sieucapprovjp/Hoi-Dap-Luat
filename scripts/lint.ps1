Write-Host "Kiểm tra cú pháp mã nguồn..." -ForegroundColor Cyan
.\.venv\Scripts\python -m py_compile app/main.py (Get-ChildItem -Path app -Recurse -Filter *.py).FullName
if ($LASTEXITCODE -eq 0) {
    Write-Host "Lint hoàn tất: cú pháp hợp lệ." -ForegroundColor Green
} else {
    Write-Host "Lint phát hiện lỗi cú pháp." -ForegroundColor Red
}
