import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AskResult } from "../api/client";
import { AskBox } from "./AskBox";

const refused: AskResult = {
  status: "refused",
  answer: "",
  citations: [],
  data_status: "current",
  updated_at: "2026-11-09T00:00:00+00:00",
  reason: "local_regulation",
  suggestion: "Hãy hỏi cơ quan thuế địa phương.",
  disclaimer: "Thông tin tham khảo, không thay thế tư vấn của cơ quan thuế hoặc kế toán.",
};

describe("AskBox", () => {
  it("hiển thị lý do và gợi ý khi bị từ chối", async () => {
    const onAsk = vi.fn().mockResolvedValue(refused);
    render(<AskBox onAsk={onAsk} />);
    fireEvent.change(screen.getByLabelText("Câu hỏi về thuế hộ kinh doanh"), {
      target: { value: "Quy định của tỉnh về thuế như thế nào?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Hỏi" }));
    await waitFor(() =>
      expect(screen.getByText(/Quy định của tỉnh/)).toBeInTheDocument(),
    );
    expect(screen.getByText("Hãy hỏi cơ quan thuế địa phương.")).toBeInTheDocument();
    expect(onAsk).toHaveBeenCalledTimes(1);
  });
});
