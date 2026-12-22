import type { MarketMovement } from "../types";

function deltaClass(pct: string): string {
  const cleaned = pct.trim().replace(/%$/, "").replace(/,/g, "");
  const num = Number(cleaned);
  if (Number.isNaN(num) || num === 0) return "delta-flat";
  return num > 0 ? "delta-up" : "delta-down";
}

function formatPrice(val: unknown): string {
  if (typeof val === "number") {
    return val.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  return String(val ?? "");
}

function formatPct(val: unknown): string {
  if (val === null || val === undefined || val === "") return "";
  if (typeof val === "number") {
    return `${val >= 0 ? "+" : ""}${val.toFixed(2)}%`;
  }
  return String(val);
}

export function normalizeMarkets(raw: unknown): MarketMovement[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((entry): entry is Record<string, unknown> => Boolean(entry && typeof entry === "object"))
    .map((entry) => ({
      symbol: String(entry.symbol ?? "").toUpperCase(),
      name: String(entry.name ?? entry.symbol ?? ""),
      price: formatPrice(entry.price),
      currency: String(entry.currency ?? "").toUpperCase(),
      change_pct: formatPct(entry.change_pct),
      five_day_change_pct: formatPct(entry.five_day_change_pct),
      note: String(entry.note ?? ""),
      url: typeof entry.url === "string" && /^https?:\/\//i.test(entry.url) ? entry.url : null,
    }))
    .filter((m) => m.symbol.length > 0);
}

export function MarketTable({
  markets,
  heading = "Market Movements",
  status,
  embedded = false,
}: {
  markets: MarketMovement[];
  heading?: string;
  status?: string;
  embedded?: boolean;
}) {
  if (!markets.length) return null;

  const table = (
    <div className="table-wrap">
      <table className="market-table">
        <thead>
          <tr>
            <th>Instrument</th>
            <th className="num">Price</th>
            <th className="num">1D</th>
            <th className="num">5D</th>
            <th>Note</th>
          </tr>
        </thead>
        <tbody>
          {markets.map((m) => (
            <tr key={`${m.symbol}-${m.price}`}>
              <td>
                {m.url ? (
                  <a href={m.url} target="_blank" rel="noopener noreferrer">
                    <strong>{m.symbol}</strong>
                  </a>
                ) : (
                  <strong>{m.symbol}</strong>
                )}
                {m.name && m.name !== m.symbol && <div className="meta">{m.name}</div>}
              </td>
              <td className="num">{`${m.price} ${m.currency}`.trim()}</td>
              <td className="num">
                {m.change_pct ? (
                  <span className={`delta ${deltaClass(m.change_pct)}`}>{m.change_pct}</span>
                ) : (
                  <span className="meta">&mdash;</span>
                )}
              </td>
              <td className="num">
                {m.five_day_change_pct ? (
                  <span className={`delta ${deltaClass(m.five_day_change_pct)}`}>{m.five_day_change_pct}</span>
                ) : (
                  <span className="meta">&mdash;</span>
                )}
              </td>
              <td>{m.note ? m.note : <span className="meta">&mdash;</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  if (embedded) {
    return <div className="embedded-markets">{table}</div>;
  }

  return (
    <section className="topic-section" id="market-movements">
      <div className="market-header-row">
        <h2>{heading}</h2>
        {status && <span className="market-status">{status}</span>}
      </div>
      {table}
    </section>
  );
}
