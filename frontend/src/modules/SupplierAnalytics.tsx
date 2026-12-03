import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts';
import { AlertTriangle, Search } from 'lucide-react';
import { fmtCompact, fmtNum } from '../api';
import {
  actionTone,
  EmptyState,
  ErrorState,
  getChartColors,
  KpiCard,
  LoadingState,
  SectionHeader,
  StatusBadge,
} from '../components/UiPrimitives';
import type { SuppliersResponse, ThemeMode } from '../types';

const TIERS = ['EXCELLENT', 'GOOD', 'WATCHLIST', 'HIGH_RISK', 'INSUFFICIENT_HISTORY'];

export function SupplierAnalytics({
  data,
  loading,
  error,
  theme,
  onRetry,
  tierFilter,
  onTierFilterChange,
  search,
  onSearchChange,
}: {
  data: SuppliersResponse | null;
  loading: boolean;
  error: string | null;
  theme: ThemeMode;
  onRetry: () => void;
  tierFilter: string[];
  onTierFilterChange: (tiers: string[]) => void;
  search: string;
  onSearchChange: (q: string) => void;
}) {
  if (loading && !data) return <LoadingState label="Computing supplier composite scorecards..." />;
  if (error) return <ErrorState message={error} onRetry={onRetry} />;
  if (!data) return <EmptyState />;

  const c = getChartColors(theme);
  const s = data.summary;
  const scored = data.suppliers.filter((r) => r.composite_score !== null);
  const tooltipStyle = {
    backgroundColor: c.surface,
    border: `1px solid ${c.border}`,
    borderRadius: 8,
    color: c.text,
    fontSize: 12,
  };

  const tierColor = (tier: string) => {
    if (tier === 'EXCELLENT') return c.success;
    if (tier === 'GOOD') return c.blue;
    if (tier === 'WATCHLIST') return c.warning;
    if (tier === 'HIGH_RISK') return c.critical;
    return c.muted;
  };

  return (
    <div className="space-y-6">
      <div
        className="sw-card px-4 py-2.5 flex items-start gap-2.5 text-xs"
        style={{ borderLeft: `3px solid ${c.warning}` }}
      >
        <AlertTriangle size={15} className="mt-0.5 shrink-0" style={{ color: c.warning }} />
        <span style={{ color: 'var(--text-secondary)' }}>
          <strong style={{ color: 'var(--text-primary)' }}>PO History Eligibility Guard:</strong>{' '}
          {data.insufficient_history_warning}
        </span>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-2.5 sm:gap-3">
        <div className="col-span-2 lg:col-span-1">
          <KpiCard
            label="Avg Composite Score"
            value={s.avg_composite_score !== null ? `${s.avg_composite_score.toFixed(1)}` : '—'}
            subtext={`${s.scored_suppliers}/${s.total_suppliers} eligible suppliers (>=3 POs)`}
            tooltip="50% OTD + 35% Fill Rate + 15% Delay Penalty (MAX(0, 100 - 5 * avg_delay_days))."
            tone="gold"
          />
        </div>
        <KpiCard
          label="Avg On-Time Delivery"
          value={s.avg_otd_rate_pct !== null ? `${s.avg_otd_rate_pct.toFixed(2)}%` : '—'}
          subtext="Completed POs on/before expected date"
          tone="success"
        />
        <KpiCard
          label="Avg Fill Rate"
          value={s.avg_fill_rate_pct !== null ? `${s.avg_fill_rate_pct.toFixed(2)}%` : '—'}
          subtext="Received qty / ordered qty"
        />
        <KpiCard
          label="Avg Delivery Delay"
          value={s.avg_delay_days !== null ? `${s.avg_delay_days.toFixed(2)} d` : '—'}
          subtext="Mean positive delay across completed POs"
          tone="warning"
        />
        <KpiCard
          label="Overdue Open POs"
          value={fmtNum(s.overdue_open_pos)}
          subtext={`Unscored (<3 POs): ${s.insufficient_history_suppliers}`}
          tone={s.overdue_open_pos > 0 ? 'critical' : 'success'}
        />
      </div>

      {/* Charts Row 1 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="sw-card p-4">
          <SectionHeader
            title="Supplier Composite Score Ranking"
            subtitle="Scored suppliers (>= 3 completed POs); unscored excluded"
          />
          <div className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={scored}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="supplier_code" tick={{ fill: c.muted, fontSize: 11 }} />
                <YAxis domain={[0, 105]} tick={{ fill: c.muted, fontSize: 11 }} />
                <Tooltip contentStyle={tooltipStyle} />
                <Bar dataKey="composite_score" name="Composite Score" radius={[4, 4, 0, 0]}>
                  {scored.map((row) => (
                    <Cell key={row.supplier_code} fill={tierColor(row.performance_tier)} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="sw-card p-4">
          <SectionHeader
            title="OTD Rate (%) vs. Fill Rate (%)"
            subtitle="Bubble size reflects completed PO volume"
          />
          <div className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <ScatterChart>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" />
                <XAxis type="number" dataKey="otd_rate_pct" name="OTD %" domain={[60, 100]} unit="%" tick={{ fill: c.muted, fontSize: 11 }} />
                <YAxis type="number" dataKey="fill_rate_pct" name="Fill %" domain={[95, 100]} unit="%" tick={{ fill: c.muted, fontSize: 11 }} />
                <ZAxis type="number" dataKey="completed_po_count" range={[80, 420]} name="Completed POs" />
                <Tooltip contentStyle={tooltipStyle} cursor={{ strokeDasharray: '3 3' }} />
                <Scatter name="Suppliers" data={scored} fill={c.gold} />
              </ScatterChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Charts Row 2 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="sw-card p-4">
          <SectionHeader
            title="Supplier Average Delivery Delay (Days)"
            subtitle="Mean days past expected delivery date on completed POs"
          />
          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={scored}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="supplier_code" tick={{ fill: c.muted, fontSize: 11 }} />
                <YAxis tick={{ fill: c.muted, fontSize: 11 }} />
                <Tooltip contentStyle={tooltipStyle} />
                <Bar dataKey="avg_delay_days" name="Avg Delay (Days)" fill={c.warning} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="sw-card p-4">
          <SectionHeader
            title="Procurement Spend Distribution"
            subtitle="Cumulative non-cancelled PO spend by supplier"
          />
          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.suppliers}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="supplier_code" tick={{ fill: c.muted, fontSize: 11 }} />
                <YAxis tick={{ fill: c.muted, fontSize: 11 }} tickFormatter={(v) => fmtCompact(v)} width={52} />
                <Tooltip contentStyle={tooltipStyle} formatter={(v: number) => fmtNum(v, 2)} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="total_po_spend" name="Total PO Spend" fill={c.blue} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Scorecard Table */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {TIERS.map((t) => {
              const active = tierFilter.includes(t);
              return (
                <button
                  key={t}
                  onClick={() =>
                    onTierFilterChange(
                      active ? tierFilter.filter((x) => x !== t) : [...tierFilter, t],
                    )
                  }
                  className="px-2.5 py-1 rounded text-[11px] font-medium cursor-pointer"
                  style={{
                    backgroundColor: active ? 'var(--accent-soft)' : 'var(--bg-surface)',
                    border: `1px solid ${active ? 'var(--border-hover)' : 'var(--border-subtle)'}`,
                    color: active ? 'var(--accent-platinum-strong)' : 'var(--text-secondary)',
                  }}
                >
                  {t}
                </button>
              );
            })}
          </div>
          <div className="relative">
            <Search size={13} className="absolute left-2.5 top-2.5" style={{ color: c.muted }} />
            <input
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search supplier..."
              className="pl-8 pr-3 py-1.5 rounded text-xs outline-none"
              style={{
                backgroundColor: 'var(--bg-surface)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--text-primary)',
              }}
            />
          </div>
        </div>

        <div className="sw-table-wrap">
          <table className="sw-table">
            <thead>
              <tr>
                <th>Code</th>
                <th>Supplier Name</th>
                <th className="text-right">Promised LT</th>
                <th className="text-right">Completed POs</th>
                <th className="text-right">Overdue POs</th>
                <th className="text-right">OTD %</th>
                <th className="text-right">Fill %</th>
                <th className="text-right">Avg Delay</th>
                <th className="text-right">PO Spend</th>
                <th className="text-right">Composite</th>
                <th>Tier</th>
              </tr>
            </thead>
            <tbody>
              {data.suppliers.map((r) => (
                <tr key={r.supplier_code}>
                  <td className="font-semibold" style={{ color: c.gold }}>{r.supplier_code}</td>
                  <td>{r.supplier_name}</td>
                  <td className="text-right tabular-nums">{r.promised_lead_time_days}d</td>
                  <td className="text-right tabular-nums">{r.completed_po_count}</td>
                  <td className="text-right tabular-nums">{r.overdue_open_po_count}</td>
                  <td className="text-right tabular-nums">
                    {r.otd_rate_pct !== null ? `${r.otd_rate_pct.toFixed(2)}%` : '—'}
                  </td>
                  <td className="text-right tabular-nums">
                    {r.fill_rate_pct !== null ? `${r.fill_rate_pct.toFixed(2)}%` : '—'}
                  </td>
                  <td className="text-right tabular-nums">
                    {r.avg_delay_days !== null ? `${r.avg_delay_days.toFixed(2)}d` : '—'}
                  </td>
                  <td className="text-right tabular-nums">{fmtNum(r.total_po_spend, 2)}</td>
                  <td className="text-right tabular-nums font-semibold">
                    {r.composite_score !== null ? r.composite_score.toFixed(2) : 'BLANK'}
                  </td>
                  <td><StatusBadge label={r.performance_tier} tone={actionTone(r.performance_tier)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
