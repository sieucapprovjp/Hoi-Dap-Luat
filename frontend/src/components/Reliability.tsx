import type { ChangelogEntry, ReliabilityResult, StatusResult } from "../api/client";
import { vi } from "../i18n/vi";

interface Props {
  status: StatusResult | null;
  changelog: ChangelogEntry[];
  reliability: ReliabilityResult | null;
}

export function Reliability({ status, changelog, reliability }: Props) {
  const metrics = reliability?.metrics ?? null;
  return (
    <div>
      <h2>{vi.reliabilityTitle}</h2>
      {status ? (
        <p>
          {vi.reliabilityUpdatedAt}{" "}
          {status.last_checked_at ?? status.updated_at}
        </p>
      ) : null}

      {metrics ? (
        <table className="metrics-table">
          <thead>
            <tr>
              <th scope="col">{vi.reliabilityTableMetric}</th>
              <th scope="col">{vi.reliabilityTableValue}</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(metrics).map(([name, value]) => (
              <tr key={name}>
                <td>{name}</td>
                <td>{value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p>{vi.reliabilityNotMeasured}</p>
      )}

      <h3>{vi.reliabilityChangelogTitle}</h3>
      {changelog.length === 0 ? (
        <p>{vi.reliabilityEmptyChangelog}</p>
      ) : (
        <ul>
          {changelog.map((entry) => (
            <li key={entry.id}>
              {entry.effective_from} — {entry.summary_vi}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
