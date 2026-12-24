import { vi } from "../i18n/vi";

const STATUS_TEXT: Record<string, { icon: string; label: string }> = {
  current: { icon: "✓", label: vi.statusCurrent },
  pending_review: { icon: "!", label: vi.statusPendingReview },
  stale: { icon: "⚠", label: vi.statusStale },
};

interface Props {
  status: string | null;
  loading: boolean;
  failed: boolean;
}

/** Banner trạng thái dữ liệu: không truyền nghĩa bằng màu sắc duy nhất. */
export function StatusBanner({ status, loading, failed }: Props) {
  if (loading) {
    return (
      <p className="status-banner status-banner--loading" role="status">
        {vi.statusLoading}
      </p>
    );
  }
  if (failed || !status) {
    return (
      <p className="status-banner status-banner--stale" role="status">
        <span aria-hidden="true">⚠ </span>
        {vi.statusError}
      </p>
    );
  }
  const known = STATUS_TEXT[status];
  const icon = known?.icon ?? "?";
  const label = known?.label ?? vi.statusUnknown;
  const modifier = known ? status : "unknown";
  return (
    <p className={`status-banner status-banner--${modifier}`} role="status">
      <span aria-hidden="true">{icon} </span>
      {label}
    </p>
  );
}
