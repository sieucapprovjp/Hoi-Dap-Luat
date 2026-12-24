import { useState } from "react";
import type { AskResult } from "../api/client";
import { vi } from "../i18n/vi";

interface Props {
  onAsk: (question: string) => Promise<AskResult>;
}

function refusedText(result: AskResult): string {
  if (result.reason === "local_regulation") return vi.refusedLocal;
  if (result.reason === "out_of_scope") return vi.refusedOutOfScope;
  return vi.refusedInsufficient;
}

export function AskBox({ onAsk }: Props) {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AskResult | null>(null);
  const [openCitations, setOpenCitations] = useState<Set<number>>(new Set());

  const toggleCitation = (chunkId: number) => {
    setOpenCitations((prev) => {
      const next = new Set(prev);
      if (next.has(chunkId)) next.delete(chunkId);
      else next.add(chunkId);
      return next;
    });
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!question.trim()) return;
    setLoading(true);
    setError(null);
    try {
      setResult(await onAsk(question.trim()));
      setOpenCitations(new Set());
    } catch {
      setResult(null);
      setError(vi.askError);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <form onSubmit={handleSubmit} noValidate>
        <div className="field">
          <label htmlFor="ask-question">{vi.askLabel}</label>
          <textarea
            id="ask-question"
            name="question"
            rows={3}
            placeholder={vi.askPlaceholder}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
        </div>
        <button type="submit" className="primary-button" disabled={loading}>
          {loading ? vi.asking : vi.askSubmit}
        </button>
      </form>

      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      {result?.status === "refused" ? (
        <div className="refused-box" role="alert">
          <h3>{vi.refusedTitle}</h3>
          <p>{refusedText(result)}</p>
          {result.suggestion ? <p>{result.suggestion}</p> : null}
        </div>
      ) : null}

      {result?.status === "answered" ? (
        <div className="answer-box">
          <p className="answer-text">{result.answer}</p>
          <h3>{vi.citationsTitle}</h3>
          <ul className="citation-list">
            {result.citations.map((citation) => {
              const open = openCitations.has(citation.chunk_id);
              const label = `${citation.so_hieu} Điều ${citation.article ?? "?"}${citation.clause ? ` Khoản ${citation.clause}` : ""}`;
              return (
                <li key={citation.chunk_id}>
                  <button
                    type="button"
                    aria-expanded={open}
                    onClick={() => toggleCitation(citation.chunk_id)}
                  >
                    {label} — {vi.citationToggle}
                  </button>
                  {open ? (
                    <div className="citation-quote">
                      <blockquote>{citation.quote}</blockquote>
                      {citation.source_url ? (
                        <p>
                          <a href={citation.source_url} target="_blank" rel="noreferrer">
                            {citation.source_url}
                          </a>
                        </p>
                      ) : null}
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
    </div>
  );
}
