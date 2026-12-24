/**
 * Lớp gọi API duy nhất của frontend (M7). Mọi fetch đi qua đây.
 * Không gửi định danh, không cookie theo dõi; credentials bị tắt.
 */

export interface AssessItem {
  id: string;
  kind: string;
  title: string;
  detail: string;
  deadline: string | null;
  legal_basis: string;
  verified: boolean;
  effective_from: string;
}

export interface AssessResult {
  data_status: string;
  updated_at: string;
  tax_year: number;
  revenue_million_vnd: number;
  group: { id: string; label: string };
  must_do: AssessItem[];
  exempt: AssessItem[];
  notes: AssessItem[];
  changes_affecting_you: Array<{
    id: string;
    summary_vi: string;
    effective_from: string;
    verified: boolean;
    doc_ref: string | null;
  }>;
  unverified: string[];
  rate_by_industry: null;
  disclaimer: string;
}

export interface AssessPayload {
  revenue_million_vnd: number;
  tax_year: number;
  industry?: string | null;
  locations?: number | null;
  channels?: string[] | null;
}

export interface AskCitation {
  chunk_id: number;
  so_hieu: string;
  article: string | null;
  clause: string | null;
  quote: string;
  source_url: string | null;
  effective_from: string;
  verified: boolean;
}

export interface AskResult {
  status: "answered" | "refused";
  answer: string;
  citations: AskCitation[];
  data_status: string;
  updated_at: string;
  reason: string | null;
  suggestion: string | null;
  disclaimer: string;
}

export interface StatusResult {
  data_status: string;
  updated_at: string;
  last_checked_at: string | null;
  pending: Array<{ so_hieu: string; detected_at: string }>;
}

export interface ChangelogEntry {
  id: string;
  effective_from: string;
  summary_vi: string;
  verified: boolean;
  doc_ref: string | null;
}

export interface ReliabilityResult {
  status: string;
  metrics: Record<string, number> | null;
  run_at: string | null;
  release_id: string | null;
}

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: "omit",
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!response.ok) {
    throw new ApiError(response.status, `Request failed: ${response.status}`);
  }
  return (await response.json()) as T;
}

export const api = {
  assess(payload: AssessPayload): Promise<AssessResult> {
    return requestJson<AssessResult>("/v1/assess", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  estimate(avgDailyMillionVnd: number, daysOpenPerYear: number): Promise<{ estimated_annual_revenue_million_vnd: number }> {
    const params = new URLSearchParams({
      avg_daily_revenue_million_vnd: String(avgDailyMillionVnd),
      days_open_per_year: String(daysOpenPerYear),
    });
    return requestJson(`/v1/assess/estimate?${params.toString()}`);
  },
  ask(question: string): Promise<AskResult> {
    return requestJson<AskResult>("/v1/ask", {
      method: "POST",
      body: JSON.stringify({ question }),
    });
  },
  getStatus(): Promise<StatusResult> {
    return requestJson<StatusResult>("/v1/status");
  },
  getChangelog(): Promise<{ entries: ChangelogEntry[] }> {
    return requestJson<{ entries: ChangelogEntry[] }>("/v1/changelog");
  },
  getReliability(): Promise<ReliabilityResult> {
    return requestJson<ReliabilityResult>("/v1/reliability");
  },
};
