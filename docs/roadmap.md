# Lộ trình phát triển dài hạn (post-hackathon)

> Dự án khởi đầu là bản nộp hackathon làm nhanh trong 1 tuần. Cuộc thi đã kết thúc;
> từ nay phát triển dài hạn: làm theo phụ thuộc kỹ thuật, mỗi bước có test và
> tiêu chí nghiệm thu rõ ràng, không còn đường tắt chạy nhanh.

Đặc tả từng module (M0–M8) nằm trong `AGENTS.md`. File này chỉ xếp thứ tự,
điều kiện qua bước và cổng chất lượng chung.

## Trạng thái hiện tại

| Module | Trạng thái | Ghi chú |
|---|---|---|
| M0 Khung dự án | Đã nghiệm thu build/chạy thật | FastAPI `/v1/health`, config, middleware, Docker 7860 (đã build image và chạy thử: health ok, frontend tĩnh được phục vụ, user non-root). LLM/Embedder có mock + provider thật Gemini/Anthropic (`app/llm/providers.py`, chọn bằng env; Anthropic embedder bị từ chối tại factory vì không có embeddings API). |
| M1 Database + migration | ✅ Đã kiểm chứng trên Postgres+pgvector thật | `app/db/models.py` (9 bảng), migration 0001 (vector/unaccent, GIN + HNSW). `test_m1_migration_requires_postgres` chạy vòng downgrade base → upgrade head → downgrade → upgrade thật khi có `TEST_DATABASE_URL` (đã chạy xanh với pgvector/pg16 qua Docker). |
| M2 Rule Engine + `/v1/assess` | Đã có engine + endpoint, nội dung pháp lý chờ kiểm chứng | `app/rules/engine.py`, `rules/rules.json` (biên 3/50 tỷ `verified=false`), `rules/changelog.json`, `POST /v1/assess` + `GET /v1/assess/estimate`. Checklist hiện là khung `verified=false` chờ đối chiếu văn bản gốc ở M3. |
| M3 Ingest PDF → chunk | ✅ Đường DB đã kiểm chứng với văn bản mẫu; OCR đã nối render | `python -m app.ingest run/reindex/amend/review/verify`; tách Chương/Điều/Khoản/Điểm, `path_text`, amend đóng `effective_to` không xoá chunk cũ, ghi DB idempotent theo `file_sha256` (test tích hợp `tests/test_db_integration.py`). `--ocr` render trang scan bằng PyMuPDF + tesseract vie (image có sẵn `tesseract-ocr-vie`). Corpus thật vẫn chờ con người tải PDF và duyệt/`verify`. |
| M4 Truy xuất + `/v1/ask` | ✅ Nguồn DB dùng SQL ứng viên thật khi có DB | `app/retrieval/` (router từ khoá, RRF, verifier mã). `records_from_db_candidates` lấy ứng viên bằng GIN full-text trên `content_norm` + pgvector `<=>` trong SQL rồi mới RRF; JSONL chỉ còn là dự phòng dev khi DB không dùng được (`ALLOW_JSONL_FALLBACK`). |
| M5 Độ mới + `data_status` | Đã có logic + CLI + endpoint, kho DB/file dự phòng song song | `app/freshness/status.py` (ưu tiên stale > pending_review > current, `STALE_AFTER_DAYS=3`), CLI `python -m app.freshness pending add/list/triage/approve/reject` + `touch-checked`, `GET /v1/status` + `/v1/changelog`; `/v1/assess` và `/v1/ask` đọc `data_status` từ đây. |
| M6 API đối tác + embed + thống kê | Đã có (kho DB/file dự phòng như M5) | `X-API-Key` lưu băm, kiểm tra origin + hạn mức riêng (429), CLI `python -m app.partners create` in khoá một lần, `/embed?partner=` chỉ logo/màu + CSP frame-ancestors, `/admin/stats` ẩn ô < k=20, events không định danh. |
| M7 Giao diện React | Đã có giao diện thật + component test | React+Vite+TS trong `frontend/src`: 3 tab Tính nghĩa vụ/Hỏi đáp/Độ tin cậy, ước tính doanh thu, banner trạng thái (không chỉ dựa vào màu), trích dẫn bấm xem, `src/i18n/vi.ts`, một lớp `api/client.ts`, nhúng partner qua CSS variables, link cổng thuế từ `config/links.json` (null + TODO). |
| M8 Eval harness | Đã có harness + golden set + gate + reliability | `python -m eval.run [--live]` (mặc định mock), `eval/golden.jsonl` 12 ca (biên theo M2, 2025 refused, ngoài phạm vi, bẫy mốc 500 triệu), `eval/report.json/.md`, `python -m eval.gate` theo `eval/thresholds.json`, `GET /v1/reliability`. Đáp án pháp lý chuẩn và corpus kiểm chứng vẫn chờ con người điền/nạp. |

## Thứ tự triển khai

```text
M0 (xong khung)
 └─> M1 Database ──> M3 Ingest ──> M4 Truy xuất/ask ──> M6 Đối tác/embed
        │                ▲                │
        └─> M2 Rule Engine┘                ├─> M5 Độ mới (gắn vào assess/ask)
             │                             └─> M8 Eval (khung chạy song song từ M4)
             └─> M7 Giao diện React (nên bắt đầu sau khi /v1/assess ổn định)
```

Các nhánh làm song song an toàn:

- Khung M8 (định dạng golden set, harness với mock) chạy song song với M4;
  đáp án pháp lý trong golden set vẫn do con người điền, để `null` + TODO.
- Vỏ giao diện M7 (bố cục, i18n) chạy song song với M5/M6 khi API đã đóng băng.

## Điều kiện qua từng bước (definition of done)

Mọi bước đều phải đạt tối thiểu:

1. Test tự động liên quan chạy xanh; không xoá test cũ để né lỗi.
2. Không hardcode ngưỡng/tỷ lệ/hạn pháp lý trong mã; dữ kiện chưa kiểm chứng
   để `null`, `verified=false`, kèm TODO.
3. Không lưu PII/IP thô/câu hỏi nguyên văn ở bất kỳ endpoint nào mới.
4. Cập nhật README/AGENTS.md nếu hành vi hoặc cách chạy thay đổi.

Riêng từng bước:

- **M1**: migration lên/xuống được trên Postgres+pgvector thật; hàm lọc hiệu
  lực theo ngày có test ca biên.
- **M2**: test biên doanh thu (0, 1_000, 1_001, 3_000, 3_001, 49_999, 50_000 triệu),
  tính phủ kín không chồng lấn, kỳ 2025 bị từ chối 422.
- **M4**: verifier trích dẫn chạy bằng mã; câu không đủ căn cứ bị refused.
- **M8**: `eval.gate` chặn phát hành khi chỉ số dưới ngưỡng trong `eval/thresholds.json`.

## Quyết định cần chốt khi tới bước đó (không chốt trước bằng suy đoán)

- Biên 3 tỷ / 50 tỷ và tỷ lệ thuế theo ngành: chờ đối chiếu văn bản gốc.
- Mô hình LLM/embedding: đã chốt hồ sơ free/nhỏ ở ADR 0001 (`gemini-3.5-flash-lite` +
  `gemini-embedding-001` @768 chiều, cần `LLM_API_KEY` free); mở lại quyết định này nếu
  eval `--live` trên golden set đã có đáp án chuẩn cho thấy không đạt ngưỡng.
- Nơi lưu rate-limit/spend-guard khi chạy nhiều instance (hiện in-memory trong
  một tiến trình, sẽ không đủ cho production nhiều replica).
- Ngưỡng kỹ thuật: điểm liên quan tối thiểu, `K` ẩn danh thống kê, số ngày `stale`.
