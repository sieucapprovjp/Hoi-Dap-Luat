import { useState } from "react";
import type { AssessPayload } from "../api/client";
import { vi } from "../i18n/vi";

const QUICK_REVENUES = [500, 1000, 3000, 50000];
const CHANNELS = [
  { value: "tien_mat", label: vi.channelCash },
  { value: "qr_vi", label: vi.channelQrWallet },
  { value: "san_online", label: vi.channelOnline },
] as const;

interface Props {
  loading: boolean;
  error: string | null;
  onSubmit: (payload: AssessPayload) => void;
  onEstimate: (avgDailyMillionVnd: number, daysOpen: number) => Promise<number>;
}

export function AssessForm({ loading, error, onSubmit, onEstimate }: Props) {
  const [revenue, setRevenue] = useState("");
  const [useEstimator, setUseEstimator] = useState(false);
  const [avgDaily, setAvgDaily] = useState("");
  const [daysOpen, setDaysOpen] = useState("");
  const [estimateText, setEstimateText] = useState<string | null>(null);
  const [industry, setIndustry] = useState("");
  const [locations, setLocations] = useState("");
  const [channels, setChannels] = useState<string[]>([]);
  const [localError, setLocalError] = useState<string | null>(null);

  const toggleChannel = (value: string) => {
    setChannels((prev) =>
      prev.includes(value) ? prev.filter((c) => c !== value) : [...prev, value],
    );
  };

  const handleEstimate = async () => {
    const avg = Number(avgDaily);
    const days = Number(daysOpen);
    if (!avgDaily || Number.isNaN(avg) || avg < 0 || !Number.isInteger(days) || days < 1 || days > 366) {
      setLocalError(vi.invalidEstimate);
      return;
    }
    setLocalError(null);
    try {
      const estimated = await onEstimate(avg, days);
      setRevenue(String(Math.round(estimated)));
      setEstimateText(`${vi.estimatedResult} ${Math.round(estimated).toLocaleString("vi-VN")} triệu đồng`);
    } catch {
      setLocalError(vi.invalidEstimate);
    }
  };

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    const value = Number(revenue);
    if (!revenue || Number.isNaN(value) || value < 0 || !Number.isInteger(value)) {
      setLocalError(vi.invalidRevenue);
      return;
    }
    setLocalError(null);
    onSubmit({
      revenue_million_vnd: value,
      tax_year: 2026,
      industry: industry || null,
      locations: locations ? Number(locations) : null,
      channels: channels.length > 0 ? channels : null,
    });
  };

  return (
    <form onSubmit={handleSubmit} noValidate>
      <div className="field">
        <label htmlFor="revenue">{vi.revenueLabel}</label>
        <input
          id="revenue"
          name="revenue"
          inputMode="numeric"
          placeholder={vi.revenuePlaceholder}
          value={revenue}
          onChange={(e) => setRevenue(e.target.value)}
        />
      </div>

      <div className="quick-row" role="group" aria-label={vi.quickRevenuePrefix}>
        <span>{vi.quickRevenuePrefix}</span>
        {QUICK_REVENUES.map((amount) => (
          <button
            key={amount}
            type="button"
            className="quick-button"
            onClick={() => setRevenue(String(amount))}
          >
            {amount.toLocaleString("vi-VN")} triệu
          </button>
        ))}
      </div>

      <div className="field">
        <label>
          <input
            type="checkbox"
            checked={useEstimator}
            onChange={(e) => setUseEstimator(e.target.checked)}
          />{" "}
          {vi.dontKnowRevenue}
        </label>
      </div>

      {useEstimator ? (
        <div className="estimator-box">
          <div className="field">
            <label htmlFor="avg-daily">{vi.avgDailyLabel}</label>
            <input
              id="avg-daily"
              inputMode="decimal"
              value={avgDaily}
              onChange={(e) => setAvgDaily(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="days-open">{vi.daysOpenLabel}</label>
            <input
              id="days-open"
              inputMode="numeric"
              value={daysOpen}
              onChange={(e) => setDaysOpen(e.target.value)}
            />
          </div>
          <button type="button" onClick={handleEstimate}>
            {vi.estimateButton}
          </button>
          {estimateText ? <p role="status">{estimateText}</p> : null}
        </div>
      ) : null}

      <div className="field">
        <label htmlFor="industry">{vi.industryLabel}</label>
        <select id="industry" value={industry} onChange={(e) => setIndustry(e.target.value)}>
          <option value="">{vi.industryUnknown}</option>
          <option value="ban_le">{vi.industryRetail}</option>
          <option value="dich_vu_an_uong">{vi.industryFood}</option>
          <option value="dich_vu_khac">{vi.industryService}</option>
        </select>
      </div>

      <div className="field">
        <label htmlFor="locations">{vi.locationsLabel}</label>
        <input
          id="locations"
          inputMode="numeric"
          value={locations}
          onChange={(e) => setLocations(e.target.value)}
        />
      </div>

      <fieldset className="field">
        <legend>{vi.channelsLegend}</legend>
        {CHANNELS.map((channel) => (
          <label key={channel.value} className="checkbox-row">
            <input
              type="checkbox"
              checked={channels.includes(channel.value)}
              onChange={() => toggleChannel(channel.value)}
            />{" "}
            {channel.label}
          </label>
        ))}
      </fieldset>

      {localError ? (
        <p className="form-error" role="alert">
          {localError}
        </p>
      ) : null}
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      <button type="submit" className="primary-button" disabled={loading}>
        {loading ? vi.assessing : vi.assessSubmit}
      </button>
    </form>
  );
}
