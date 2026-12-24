import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { AssessResult } from "../api/client";
import { AssessResultView } from "./AssessResult";

const fixture: AssessResult = {
  data_status: "current",
  updated_at: "2026-11-09T00:00:00+00:00",
  tax_year: 2026,
  revenue_million_vnd: 800,
  group: { id: "g1", label: "Doanh thu đến 1 tỷ đồng" },
  must_do: [
    {
      id: "common-declare",
      kind: "must_do",
      title: "Kê khai thuế theo quy định hiện hành",
      detail: "Thực hiện kê khai theo quy định hiện hành.",
      deadline: null,
      legal_basis: "",
      verified: false,
      effective_from: "2026-01-01",
    },
  ],
  exempt: [
    {
      id: "g1-threshold",
      kind: "exempt",
      title: "Được miễn trong ngưỡng doanh thu theo quy định hiện hành",
      detail: "Thuộc diện được miễn theo quy định hiện hành.",
      deadline: null,
      legal_basis: "",
      verified: true,
      effective_from: "2026-01-01",
    },
  ],
  notes: [],
  changes_affecting_you: [
    {
      id: "threshold-500-to-1000",
      summary_vi: "Ngưỡng thay đổi từ 500 triệu lên 1 tỷ đồng.",
      effective_from: "2026-01-01",
      verified: false,
      doc_ref: null,
    },
  ],
  unverified: ["common-declare"],
  rate_by_industry: null,
  disclaimer: "Thông tin tham khảo, không thay thế tư vấn của cơ quan thuế hoặc kế toán.",
};

describe("AssessResultView", () => {
  it("hiển thị ba khối Phải làm / Được miễn và khối thay đổi", () => {
    render(<AssessResultView result={fixture} />);
    expect(screen.getByText("Nhóm doanh thu: Doanh thu đến 1 tỷ đồng")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Phải làm" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Được miễn" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Điều gì đã đổi với bạn" })).toBeInTheDocument();
    expect(screen.getByText(/Ngưỡng thay đổi từ 500 triệu/)).toBeInTheDocument();
  });

  it("gắn nhãn chưa đối chiếu cho mục verified=false", () => {
    render(<AssessResultView result={fixture} />);
    expect(screen.getAllByText("Chưa đối chiếu").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/chưa có hạn đã kiểm chứng/).length).toBeGreaterThanOrEqual(1);
  });

  it("hiển thị trạng thái rỗng khi chưa có kết quả", () => {
    render(<AssessResultView result={null} />);
    expect(screen.getByText(/Kết quả sẽ hiện tại đây/)).toBeInTheDocument();
  });
});
