# ADR 0001 — Chốt hồ sơ model free/nhỏ: Gemini Flash-Lite + Gemini Embedding 001 (768)

- Trạng thái: Đã chốt (2026-12-25), chờ kiểm chứng lại bằng eval `--live`
- Bối cảnh: M0 yêu cầu ít nhất hai bản cài đặt LLM/Embedder (Gemini, Anthropic)
  chọn bằng biến môi trường; việc chọn model cuối được hoãn tới khi có golden
  set (roadmap: "chọn sau khi chạy golden set trên 2–3 mô hình"). Dự án chưa có
  API key trả phí và ưu tiên chi phí bằng 0 ở giai đoạn hiện tại.

## Quyết định

Hồ sơ production mặc định khi bật provider thật:

| Vai trò | Model | Ghi chú |
|---|---|---|
| LLM giải thích (tầng 2) | `gemini-3.5-flash-lite` | Model Flash-Lite nhỏ nhất hiện hành; trên trang pricing chính thức của Gemini API thuộc Free Tier ("Free of charge" input/output), giá Paid dự phòng $0.30/$2.50 mỗi 1M token |
| Embedding | `gemini-embedding-001` cắt MRL xuống **768** chiều (`outputDimensionality`) | Free Tier "Free of charge"; docs khuyến nghị 768/1536/3072 với chất lượng gần tương đương (MTEB 67.99 @768 so với 68.17 @1536) — chọn 768 cho gọn cột vector |

- Mã đặt sẵn các mặc định này trong `app/core/config.py`
  (`GEMINI_MODEL`, `GEMINI_EMBED_MODEL`, `EMBED_DIM=768`); đổi model khác vẫn
  chỉ là đổi biến môi trường (`.env.example` mục "Hồ sơ miễn phí/nhỏ đã chốt").
- `MockEmbedder` mặc định cũng đổi sang 768 chiều để mặc định khớp
  `settings.EMBED_DIM` (test `test_embed_dim_matches_mock_embedder` khóa điều này).
- `GeminiEmbedder` gửi `outputDimensionality` cho dòng `gemini-embedding-*`
  và chuẩn hoá vector về đơn vị (đúng lưu ý của tài liệu Gemini cho bản cắt chiều).

## Phương án đã xét và loại

- **Model lớn hơn / Anthropic Haiku**: chất lượng cao hơn kỳ vọng nhưng trả phí
  theo token; chưa có số liệu eval chứng minh cần thiết ở giai đoạn này.
  Anthropic vẫn giữ làm provider dự phòng (`ANTHROPIC_MODEL`).
- **Model local nhỏ (Ollama)**: miễn phí tuyệt đối nhưng máy hiện tại chưa cài
  Ollama, phải thêm hạ tầng chạy model trong Docker image 7860 và tự lo
  tiếng Việt/JSON cho model 3B — chi phí vận hành cao hơn lợi ích khi đã có
  free tier mây.

## Hệ quả

- Cần API key free từ Google AI Studio (`LLM_API_KEY`) để chạy `--live`;
  không có key thì hệ thống vẫn chạy mock cho dev/test như cũ.
- Free Tier có điều khoản nội dung dùng để cải thiện sản phẩm (theo trang
  pricing): chấp nhận được vì passages là văn bản pháp luật công khai và hệ
  thống không gửi dữ liệu cá nhân/câu hỏi nguyên văn (nguyên tắc bất biến 6) —
  vẫn phải giữ nguyên tắc này khi bật provider thật.
- Rate limit free tier thấp hơn paid: ứng dụng đã có rate-limit/spend-guard;
  khi eval `--live` cho thấy chất lượng/không đạt ngưỡng, quyết định này được
  mở lại (đổi sang Flash thường hoặc Anthropic) thay vì âm thầm hạ chuẩn.
- DB tạo mới dùng cột vector 768 chiều theo `EMBED_DIM`; DB đã tạo ở 384 phải
  tạo migration mới + reindex nếu muốn đổi chiều (đúng cảnh báo trong config).
