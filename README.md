# Rõ Luật (Policy Knowledge Engine)

**Repository:** [github.com/sieucapprovjp/Hoi-Dap-Luat](https://github.com/sieucapprovjp/Hoi-Dap-Luat)

> **Lớp tri thức chính sách thuế hộ kinh doanh có kiểm chứng và cam kết.**
> Giai đoạn hiện tại: **post-hackathon** — dự án khởi đầu là bản nộp cuộc thi làm nhanh trong 1 tuần,
> nay phát triển dài hạn theo thứ tự phụ thuộc kỹ thuật. Lộ trình và tiêu chí nghiệm thu: [`docs/roadmap.md`](docs/roadmap.md).

Website giới thiệu chứng minh tính năng: miễn phí, không quảng cáo, không đăng nhập.
Mục tiêu là cung cấp API và khung nhúng cho ngân hàng, ví điện tử, phần mềm bán hàng POS tích hợp vào ứng dụng của họ.

---

## 1. Nguyên tắc cốt lõi (10 nguyên tắc bất biến)

1. **Tất định bằng mã:** Nghĩa vụ thuế do bộ quy tắc (`rules`) xác định bằng code. LLM chỉ giải thích hoặc phân loại, không bao giờ tính toán số liệu hay quyết định nghĩa vụ.
2. **Không trả lời từ trí nhớ:** Mọi giải thích Tầng 2 phải dựa trên trích đoạn văn bản pháp luật được truy xuất và có trích dẫn. Thiếu căn cứ thì từ chối.
3. **Không bịa dữ kiện pháp lý:** Giá trị chưa biết đặt `null`, gắn `verified=false` và ghi `TODO` để con người đối chiếu văn bản gốc.
4. **Không hardcode:** Toàn bộ ngưỡng, tỷ lệ, hạn nộp nằm trong cấu hình có `effective_from`.
5. **Hiển thị Tầng 1 bằng template:** Không để LLM viết lại nội dung nghĩa vụ đã tính toán.
6. **Không thu thập PII:** Không lưu IP thô, không lưu user ID, không lưu câu hỏi nguyên văn. Thống kê theo chủ đề chỉ hiển thị khi đạt ngưỡng $k$-anonymity.
7. **Đối tác chỉ đổi logo và màu sắc:** Không chèn quảng cáo hoặc bán chéo sản phẩm trong nội dung.
8. **Không crawl/scrape:** Văn bản pháp luật là PDF tải tay do con người đặt vào `data/raw`.
9. **Giọng văn quy chuẩn:** Khách quan, trung thực, câu ngắn; dùng "theo quy định hiện hành", "được miễn", "cần chú ý"; không dùng "bạn phải", không dùng "bỏ qua". Mọi kết quả đều kèm disclaimer: *"Thông tin tham khảo, không thay thế tư vấn của cơ quan thuế hoặc kế toán."*
10. **Phạm vi trung ương:** Chỉ áp dụng văn bản công khai cấp trung ương. Câu hỏi quy định địa phương sẽ từ chối và hướng dẫn liên hệ cơ quan thuế địa phương.

---

## 2. Cấu trúc Thư mục

```text
├── app/                  # Mã nguồn Backend FastAPI
│   ├── api/v1/           # API Endpoints (health, assess, ask, status, changelog)
│   ├── core/             # Cấu hình, bảo mật, middleware, k-anonymity
│   ├── rules/            # Engine quy tắc thuế hộ kinh doanh
│   ├── retrieval/        # Hybrid search (Postgres full-text + pgvector cosine)
│   ├── ingest/           # Pipeline trích xuất PDF Điều/Khoản
│   ├── freshness/        # Quản lý văn bản mới và data_status
│   ├── partners/         # API key đối tác (chỉ lưu băm), CLI tạo khóa
│   ├── stats/            # Sự kiện ẩn danh + thống kê k-anonymity
│   ├── db/               # Models SQLAlchemy, session, lọc hiệu lực, seed/reindex
│   └── llm/              # Interfaces LLMClient/Embedder, bản Mock + provider thật Gemini/Anthropic
├── rules/                # rules.json có phiên bản, changelog.json
├── data/
│   ├── raw/              # PDF văn bản pháp luật gốc (tải thủ công)
│   └── processed/        # Dữ liệu chunking JSONL kiểm tra
├── eval/                 # Golden set và harness kiểm thử chất lượng
├── frontend/             # Giao diện React + Vite + TypeScript (Mobile-first)
├── migrations/           # Alembic migrations (schema Postgres + pgvector)
├── docs/                 # roadmap.md, adr/ (quyết định kiến trúc)
├── tests/                # Bộ kiểm thử tự động pytest
├── scripts/              # Scripts phát triển (dev, test, lint, migrate)
├── Dockerfile            # Multi-stage Dockerfile cho Hugging Face & Render
├── .env.example          # Mẫu biến môi trường
└── README.md
```

---

## 3. Cài đặt và Chạy Cục bộ

### Yêu cầu:
- Python 3.11+ (khuyến nghị 3.12)
- Node.js 20+ và npm (để phát triển Frontend)
- PostgreSQL + pgvector khi chạy đường DB thật và test tích hợp (tạo nhanh bằng Docker, xem mục 5);
  không có DB thì hệ thống tự dùng kho file/JSONL dự phòng cho dev
- Tesseract bản tiếng Việt (`vie`) chỉ khi chạy ingest với `--ocr` trên PDF scan

### Các bước:
1. **Clone repo và tạo môi trường ảo Python:**
   ```bash
   git clone https://github.com/sieucapprovjp/Hoi-Dap-Luat.git
   cd Hoi-Dap-Luat
   python -m venv .venv
   # Kích hoạt trên Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   # Kích hoạt trên Linux/macOS:
   source .venv/bin/activate
   ```

2. **Cài đặt dependencies backend:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Cấu hình biến môi trường:**
   ```bash
   cp .env.example .env
   ```
   Mặc định `.env.example` dùng provider `mock` (không cần API key). Hồ sơ model
   free/nhỏ đã chốt xem [`docs/adr/0001-chon-ho-so-free-gemini-flash-lite.md`](docs/adr/0001-chon-ho-so-free-gemini-flash-lite.md)
   (Gemini Flash-Lite + Embedding cắt 768 chiều, đặt trong `.env` khi có `LLM_API_KEY` free).
   Nếu dùng `DATABASE_URL` thật, tạo schema trước:
   ```bash
   alembic upgrade head
   ```

4. **Chạy kiểm thử:**
   ```bash
   pytest -q            # backend: 108 passed + 2 skipped khi chưa có DB thật
   cd frontend && npm test && npm run build
   # Hoặc trên Windows:
   .\scripts\test.ps1
   ```
   Muốn chạy thêm test migration/tích hợp DB thật (110 passed), dựng Postgres+pgvector
   rồi đặt `TEST_DATABASE_URL` (xem chú thích trong `.env.example`), ví dụ bằng Docker:
   ```bash
   docker run -d --name ro-luat-test-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=ro_luat_test -p 55432:5432 pgvector/pgvector:pg16
   # TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:55432/ro_luat_test
   ```

5. **Khởi chạy máy chủ phát triển:**
   ```bash
   uvicorn app.main:app --reload --host 127.0.0.1 --port 7860
   # Hoặc:
   .\scripts\dev.ps1
   ```
   Truy cập API Health Check tại: `http://localhost:7860/v1/health`  
   Tài liệu Swagger OpenAPI: `http://localhost:7860/docs`

---

## 4. Triển khai (Deployment)

Dự án được đóng gói thành một Docker image duy nhất (multi-stage: build React frontend thành static assets, sau đó FastAPI phục vụ cả API và static files trên cổng `7860`).

### A. Triển khai lên Hugging Face Spaces (Docker)
1. Tạo một Space mới trên Hugging Face.
2. Chọn SDK là **Docker**.
3. Cổng mặc định của Hugging Face Space là `7860` (đã được cấu hình trong `Dockerfile`).
4. Thiết lập các Secret / Environment Variables trên Hugging Face:
   - `DATABASE_URL`: Đường dẫn Neon PostgreSQL + pgvector
   - `LLM_PROVIDER`: `gemini` (hoặc `anthropic`, `mock`)
   - `LLM_API_KEY`: API key của mô hình
   - `EMBED_PROVIDER`: `gemini` (hoặc `mock`; Anthropic không có embeddings API)
   - `EMBED_DIM`: `768` — phải khớp cột vector ở DB của hồ sơ free đã chốt (ADR 0001)
   - `ADMIN_TOKEN`: Khóa quản trị hệ thống
   - `SPEND_GUARD_USD_PER_DAY`: Ngưỡng ngân sách bảo vệ
5. Push mã nguồn lên repo Git của Space. Hugging Face sẽ tự động build và chạy container với người dùng non-root (`UID 1000`).

### B. Triển khai lên Render
1. Tạo một **Web Service** mới trên Render.
2. Kết nối với repository GitHub của dự án.
3. Chọn môi trường là **Docker**.
4. Thiết lập biến môi trường trên Render Dashboard:
   - `PORT`: `7860`
   - `DATABASE_URL`, `LLM_PROVIDER`, `LLM_API_KEY`, v.v. (tương tự như trên).
5. Render sẽ build Dockerfile nhiều giai đoạn và khởi chạy ứng dụng.

---

## 5. Trạng thái hiện tại và giới hạn đã biết

- **Đã có (M0–M8):** `/v1/health`, config bằng biến môi trường, rate-limit/spend-guard
  in-memory, interface LLM/Embedder với bản mock + provider thật Gemini/Anthropic,
  Docker cổng 7860; schema Postgres+pgvector với migration đã kiểm chứng lên/xuống trên
  Postgres thật; Rule Engine + `/v1/assess`; ingest PDF (gồm OCR `--ocr` với tesseract vie);
  truy xuất lai + `/v1/ask` (ứng viên SQL GIN/pgvector khi có DB); độ mới `data_status`;
  API đối tác + khung nhúng; giao diện React thật; eval harness + cổng phát hành.
  Chi tiết trạng thái từng module: [`docs/roadmap.md`](docs/roadmap.md).
- **Giới hạn hiện tại, không được hiểu là đã sẵn sàng production:**
  - Chưa có corpus pháp lý đã duyệt (`verified=true`) và đáp án chuẩn trong golden set —
    nội dung pháp lý vẫn `verified=false` chờ con người đối chiếu văn bản gốc. Model
    LLM/embedding đã chốt hồ sơ free ở ADR 0001 (Flash-Lite + Embedding 001 @768,
    cần `LLM_API_KEY` free để chạy eval `--live` kiểm chứng lại quyết định này).
  - Rate limiter và Spend Guard lưu state **trong bộ nhớ của một tiến trình**; chạy nhiều
    instance/replica sẽ không còn đúng.
  - Khi `ENVIRONMENT=production`, ứng dụng từ chối khởi động nếu thiếu `ADMIN_TOKEN`
    bí mật thật hoặc nếu `ALLOWED_ORIGINS` chứa `"*"` — phải cấu hình cụ thể qua `.env`.

---

## 6. Kiểm thử Chấp nhận (Acceptance Checklist M0 — mốc lịch sử hackathon)

- [x] Dockerfile đa tầng build frontend Node.js và chạy backend Python trên cổng 7860 với người dùng non-root.
- [x] Endpoint `GET /v1/health` trả về `{"status":"ok","release":"<id>"}` kèm security headers.
- [x] Cấu hình `pydantic-settings` đọc đầy đủ các biến môi trường bắt buộc.
- [x] Interface `LLMClient` và `Embedder` với bản Mock tất định (deterministic), kèm provider thật Gemini/Anthropic.
- [x] Middleware bảo vệ: Rate limit, Spend Guard, băm IP với muối quay vòng không lưu IP thô.
- [x] Bộ test `pytest` toàn dự án chạy xanh: 108 passed + 2 skipped khi chưa có DB thật; 110 passed với `TEST_DATABASE_URL` (Postgres+pgvector).
- [x] Không lưu bất kỳ secret/khóa bí mật nào trong repository.
