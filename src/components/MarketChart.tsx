import type { MarketCurrency } from "../lib/tauri";

const divine = "Metadata/Items/Currency/CurrencyModValues";
const priceFormat = new Intl.NumberFormat("ru-RU", { maximumSignificantDigits: 6 });

export function MarketChart({ row, hours, utc, archiveEnd }: {
  row: MarketCurrency; hours: number; utc: boolean; archiveEnd?: number | null;
}) {
  const points = row.points;
  if (!points.length) return <small>{row.name} · пока нет почасовых данных GGG</small>;
  const [firstHour, firstPrice] = points[0];
  const [lastHour, lastPrice] = points[points.length - 1];
  const low = Math.min(...points.map(([, price]) => price));
  const high = Math.max(...points.map(([, price]) => price));
  const padding = (high - low) * 0.15 || high * 0.01 || 1;
  const lower = Math.max(0, low - padding);
  const upper = high + padding;
  const boundary = archiveEnd ?? Math.floor(Date.now() / 3600000) * 3600;
  const cutoff = Math.min(firstHour, boundary - (hours + 1) * 3600);
  const x = (hour: number) => 95 + 680 * (hour - cutoff) / (boundary - cutoff);
  const y = (price: number) => 185 - 165 * (price - lower) / (upper - lower);
  const path = points.map(([hour, price], index) =>
    `${index > 0 && hour - points[index - 1][0] === 3600 ? "L" : "M"}${x(hour)} ${y(price)}`).join(" ");
  const color = lastPrice > firstPrice ? "var(--theme-positive,#7acba3)" : lastPrice < firstPrice ? "var(--theme-negative,#ee8d95)" : "var(--scanner-muted)";
  const unit = row.id === divine ? "Сфера возвышения" : "Божественная сфера";
  const stamp = new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeStyle: "short", timeZone: utc ? "UTC" : undefined });
  const tick = new Intl.DateTimeFormat("ru-RU", hours > 24
    ? { day: "2-digit", month: "2-digit", timeZone: utc ? "UTC" : undefined }
    : { hour: "2-digit", minute: "2-digit", timeZone: utc ? "UTC" : undefined });

  const date = new Intl.DateTimeFormat("ru-RU", {
    day: "2-digit", month: "2-digit", year: archiveEnd || hours > 4 ? "numeric" : undefined,
    timeZone: utc ? "UTC" : undefined,
  });
  const firstDate = date.format(firstHour * 1000);
  const lastDate = date.format(lastHour * 1000);
  const dates = firstDate === lastDate ? firstDate : `${firstDate} — ${lastDate}`;
  const zone = utc ? "UTC" : new Intl.DateTimeFormat().resolvedOptions().timeZone;
  const span = Math.floor((boundary - cutoff) / 3600);
  const tickStep = hours <= 6 ? 1 : hours <= 24 ? 3 : 24;
  const ticks = Array.from({ length: Math.ceil(span / tickStep) }, (_, i) => cutoff + i * tickStep * 3600);

  return <div className="market-chart">
    <small>Цена за 1 · {row.name} — {priceFormat.format(lastPrice)} ({unit}) · {stamp.format(lastHour * 1000)}{utc ? " UTC" : ""}</small>
    <svg viewBox="0 0 800 230" role="img" aria-label={`История цены: ${row.name}`}>
      {[0, 1, 2, 3].map(index => {
        const price = lower + (upper - lower) * index / 3;
        return <g key={index}>
          <line x1="95" x2="775" y1={y(price)} y2={y(price)} stroke="var(--scanner-border)" />
          <text x="88" y={y(price) + 4} textAnchor="end">{priceFormat.format(price)}</text>
        </g>;
      })}
      {ticks.map(hour => <g key={hour}>
        <line x1={x(hour)} x2={x(hour)} y1="20" y2="185" stroke="var(--scanner-border)" />
        <text x={x(hour)} y="205" textAnchor="middle">{tick.format(hour * 1000)}</text>
      </g>)}
      <text x="95" y="225">{dates} · {zone}</text>
      <text transform="translate(14 104) rotate(-90)" textAnchor="middle">{unit}</text>
      <path d={path} fill="none" stroke={color} strokeWidth="2" />
      {points.map(([hour, price]) => <circle key={hour} cx={x(hour)} cy={y(price)} r="3" fill={color}>
        <title>{stamp.format(hour * 1000)} · {priceFormat.format(price)} {unit}</title>
      </circle>)}
    </svg>
  </div>;
}
