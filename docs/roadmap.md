# Lộ trình phát triển dài hạn (post-hackathon)

> Dự án khởi đầu là bản nộp hackathon làm nhanh trong 1 tuần. Cuộc thi đã kết thúc;
> từ nay phát triển dài hạn: làm theo phụ thuộc kỹ thuật, mỗi bước có test và
> tiêu chí nghiệm thu rõ ràng, không còn đường tắt chạy nhanh.

Đặc tả từng module (M0–M8) nằm trong `AGENTS.md`. File này chỉ xếp thứ tự,
điều kiện qua bước và cổng chất lượng chung.

## Trạng thái hiện tại

| Module | Trạng thái | Ghi chú |
|---|---|---|
| M0 Khung dự án | Đã có (khung) | FastAPI `/v1/health`, config, middleware, mock LLM/Embedder, Docker 7860. Frontend mới là placeholder tĩnh, chưa phải React+TS. |
| M1 Database + migration | Đã có schema + migration, chờ kiểm chứng trên Postgres thật | `app/db/models.py` (9 bảng), `migrations/versions/0001_initial_schema.py` (vector/unaccent, GIN + HNSW), `app/db/effective.py`, seed/reindex. Đã kiểm chứng offline-SQL; chạy lên/xuống thật cần `TEST_DATABASE_URL`. |
| M2 Rule Engine + `/v1/assess` | Đã có engine + endpoint, nội dung pháp lý chờ kiểm chứng | `app/rules/engine.py`, `rules/rules.json` (biên 3/50 tỷ `verified=false`), `rules/changelog.json`, `POST /v1/assess` + `GET /v1/assess/estimate`. Checklist hiện là khung `verified=false` chờ đối chiếu văn bản gốc ở M3. |
| M3 Ingest PDF → chunk | Đã có parser + CLI + dry-run, ghi DB chờ nối Postgres | `python -m app.ingest run/reindex/amend/review/verify`; tách Chương/Điều/Khoản/Điểm, `path_text`, amend đóng `effective_to` không xoá chunk cũ. OCR là hook báo rõ khi thiếu công cụ. |
| M4 Truy xuất + `/v1/ask` | Đã có lõi truy xuất lai + endpoint + verifier, nguồn DB là đường dự phòng JSONL khi chưa nối DB | `app/retrieval/` (router từ khoá, RRF từ khoá+vector, verifier mã: chunk_id/quote/con số lạ/điểm liên quan), `POST /v1/ask`. SQL full-text/pgvector thật sẽ thay tầng nạp candidate khi nối Postgres. |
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
- Mô hình LLM/embedding: chọn sau khi chạy golden set (M8) trên 2–3 ứng viên.
- Nơi lưu rate-limit/spend-guard khi chạy nhiều instance (hiện in-memory trong
  một tiến trình, sẽ không đủ cho production nhiều replica).
- Ngưỡng kỹ thuật: điểm liên quan tối thiểu, `K` ẩn danh thống kê, số ngày `stale`.
