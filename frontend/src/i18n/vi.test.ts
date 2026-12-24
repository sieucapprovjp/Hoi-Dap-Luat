import { describe, expect, it } from "vitest";
import { vi } from "./vi";

describe("i18n vi", () => {
  it("disclaimer khớp đúng nguyên văn backend", () => {
    expect(vi.disclaimer).toBe(
      "Thông tin tham khảo, không thay thế tư vấn của cơ quan thuế hoặc kế toán.",
    );
  });

  it("không dùng cách nói bị cấm trong giọng văn", () => {
    const allText = Object.values(vi).join("\n").toLowerCase();
    expect(allText).not.toContain("bạn phải");
    expect(allText).not.toContain("bỏ qua");
  });
});
