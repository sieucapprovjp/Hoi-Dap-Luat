Write-Host "Chạy Alembic migration (Module M1)..." -ForegroundColor Cyan
if (Get-Command alembic -ErrorAction SilentlyContinue) {
    alembic upgrade head
} else {
    Write-Host "Alembic chưa được cấu hình hoặc cài đặt trong M0. Sẽ triển khai tại M1." -ForegroundColor Yellow
}
