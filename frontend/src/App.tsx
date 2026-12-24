import { useCallback, useEffect, useState } from "react";
import { api } from "./api/client";
import type {
  AssessPayload,
  AssessResult,
  ChangelogEntry,
  ReliabilityResult,
  StatusResult,
} from "./api/client";
import { AssessForm } from "./components/AssessForm";
import { AssessResultView } from "./components/AssessResult";
import { AskBox } from "./components/AskBox";
import { Reliability } from "./components/Reliability";
import { StatusBanner } from "./components/StatusBanner";
import links from "./config/links.json";
import { vi } from "./i18n/vi";

type Tab = "assess" | "ask" | "reliability";

const taxPortalUrl: string | null = (links as { tax_portal_url: string | null }).tax_portal_url;

export function App() {
  const [tab, setTab] = useState<Tab>("assess");
  const [status, setStatus] = useState<StatusResult | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);
  const [statusFailed, setStatusFailed] = useState(false);
  const [changelog, setChangelog] = useState<ChangelogEntry[]>([]);
  const [reliability, setReliability] = useState<ReliabilityResult | null>(null);

  const [assessLoading, setAssessLoading] = useState(false);
  const [assessError, setAssessError] = useState<string | null>(null);
  const [assessResult, setAssessResult] = useState<AssessResult | null>(null);

  // Nhúng đối tác: /embed?partner=<id> được server tiêm CSS variables màu/logo.
  const partnerId = new URLSearchParams(window.location.search).get("partner");

  const loadMeta = useCallback(async () => {
    setStatusLoading(true);
    setStatusFailed(false);
    const [statusResult, changelogResult, reliabilityResult] = await Promise.allSettled([
      api.getStatus(),
      api.getChangelog(),
      api.getReliability(),
    ]);
    if (statusResult.status === "fulfilled") {
      setStatus(statusResult.value);
    } else {
      setStatusFailed(true);
    }
    if (changelogResult.status === "fulfilled") {
      setChangelog(changelogResult.value.entries);
    }
    if (reliabilityResult.status === "fulfilled") {
      setReliability(reliabilityResult.value);
    }
    setStatusLoading(false);
  }, []);

  useEffect(() => {
    void loadMeta();
  }, [loadMeta]);

  const handleAssess = async (payload: AssessPayload) => {
    setAssessLoading(true);
    setAssessError(null);
    try {
      setAssessResult(await api.assess(payload));
    } catch {
      setAssessError(vi.assessError);
    } finally {
      setAssessLoading(false);
    }
  };

  const handleEstimate = async (avgDaily: number, daysOpen: number) => {
    const result = await api.estimate(avgDaily, daysOpen);
    return result.estimated_annual_revenue_million_vnd;
  };

  const tabs: Array<{ id: Tab; label: string }> = [
    { id: "assess", label: vi.tabAssess },
    { id: "ask", label: vi.tabAsk },
    { id: "reliability", label: vi.tabReliability },
  ];

  return (
    <div className="app-shell">
      <header className="app-header">
        {partnerId ? <div className="partner-logo" aria-hidden="true" /> : null}
        <div>
          <h1>{vi.appTitle}</h1>
          <p>{vi.appTagline}</p>
        </div>
      </header>

      <StatusBanner
        status={status?.data_status ?? null}
        loading={statusLoading}
        failed={statusFailed}
      />

      <nav className="tab-bar" aria-label="Điều hướng">
        {tabs.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={tab === item.id}
            className={tab === item.id ? "tab-button tab-button--active" : "tab-button"}
            onClick={() => setTab(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>

      <main>
        {tab === "assess" ? (
          <section aria-label={vi.tabAssess}>
            <AssessForm
              loading={assessLoading}
              error={assessError}
              onSubmit={(payload) => void handleAssess(payload)}
              onEstimate={handleEstimate}
            />
            <AssessResultView result={assessResult} />
          </section>
        ) : null}

        {tab === "ask" ? (
          <section aria-label={vi.tabAsk}>
            <AskBox onAsk={(question) => api.ask(question)} />
          </section>
        ) : null}

        {tab === "reliability" ? (
          <section aria-label={vi.tabReliability}>
            <Reliability status={status} changelog={changelog} reliability={reliability} />
          </section>
        ) : null}
      </main>

      <footer className="app-footer">
        <p>{vi.disclaimer}</p>
        {taxPortalUrl ? (
          <a href={taxPortalUrl} target="_blank" rel="noreferrer">
            {vi.taxPortalLink}
          </a>
        ) : (
          <p>{vi.taxPortalTodo}</p>
        )}
      </footer>
    </div>
  );
}
