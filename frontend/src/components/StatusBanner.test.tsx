import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBanner } from "./StatusBanner";

describe("StatusBanner", () => {
  it("hiển thị nhãn chữ cho trạng thái current, không chỉ dựa vào màu", () => {
    render(<StatusBanner status="current" loading={false} failed={false} />);
    const banner = screen.getByRole("status");
    expect(banner).toHaveTextContent("Thông tin hiện hành");
    expect(banner).toHaveTextContent("✓");
  });

  it("hiển thị cảnh báo stale kèm biểu tượng và chữ", () => {
    render(<StatusBanner status="stale" loading={false} failed={false} />);
    expect(screen.getByRole("status")).toHaveTextContent("Thông tin có thể đã cũ");
  });

  it("hiển thị trạng thái đang tải", () => {
    render(<StatusBanner status={null} loading failed={false} />);
    expect(screen.getByRole("status")).toHaveTextContent("Đang tải trạng thái dữ liệu");
  });
});
