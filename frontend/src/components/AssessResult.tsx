import type { AssessItem, AssessResult } from "../api/client";
import { vi } from "../i18n/vi";

function ItemCard({ item }: { item: AssessItem }) {
  return (
    <article className="result-item">
      <h4>
        {item.title}
        {!item.verified ? (
          <span className="badge-unverified"> {vi.unverifiedBadge}</span>
        ) : null}
      </h4>
      <p>{item.detail}</p>
      <p className="item-meta">
        {vi.deadlineLabel} {item.deadline ?? vi.deadlineTodo}
      </p>
      <p className="item-meta">
        {vi.legalBasisLabel} {item.legal_basis || vi.legalBasisTodo}
      </p>
    </article>
  );
}

function Section({ title, items }: { title: string; items: AssessItem[] }) {
  if (items.length === 0) return null;
  return (
    <section aria-label={title}>
      <h3>{title}</h3>
      {items.map((item) => (
        <ItemCard key={item.id} item={item} />
      ))}
    </section>
  );
}

interface Props {
  result: AssessResult | null;
}

export function AssessResultView({ result }: Props) {
  if (!result) {
    return <p className="empty-state">{vi.assessEmpty}</p>;
  }
  return (
    <div className="assess-result">
      <h2>
        {vi.resultGroupPrefix} {result.group.label}
      </h2>
      {result.unverified.length > 0 ? (
        <p className="unverified-notice" role="note">
          ⚠ {vi.unverifiedNotice}
        </p>
      ) : null}
      {result.changes_affecting_you.length > 0 ? (
        <section className="changes-box" aria-label={vi.changesTitle}>
          <h3>{vi.changesTitle}</h3>
          <ul>
            {result.changes_affecting_you.map((entry) => (
              <li key={entry.id}>{entry.summary_vi}</li>
            ))}
          </ul>
        </section>
      ) : null}
      <Section title={vi.mustDoTitle} items={result.must_do} />
      <Section title={vi.exemptTitle} items={result.exempt} />
      <Section title={vi.notesTitle} items={result.notes} />
    </div>
  );
}
