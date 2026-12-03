import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertCircle, ArrowUpDown, Search } from 'lucide-react';
import { fmtCompact, fmtNum } from '../api';
import {
  actionTone,
  EmptyState,
  ErrorState,
  getChartColors,
  KpiCard,
  LoadingState,
  PaginationBar,
  SectionHeader,
  StatusBadge,
} from '../components/UiPrimitives';
import type { ReplenishmentResponse, ThemeMode } from '../types';

const ALL_ACTIONS = [
  'REORDER_URGENT_STOCKOUT',
  'REORDER_URGENT_BELOW_SAFETY',
  'REORDER_STANDARD',
  'EXPEDITE_OVERDUE_PO',
  'OK',
  'NO_REORDER_ZERO_DEMAND',
];

export function ReplenishmentIntelligence({
  data,
  loading,
  error,
  theme,
  onRetry,
  actionFilter,
  onActionFilterChange,
  search,
  onSearchChange,
  sortBy,
  onSortChange,
  onPageChange,
}: {
  data: ReplenishmentResponse | null;
  loading: boolean;
  error: string | null;
  theme: ThemeMode;
  onRetry: () => void;
  actionFilter: string[];
  onActionFilterChange: (actions: string[]) => void;
  search: string;
  onSearchChange: (q: string) => void;
  sortBy: string;
  onSortChange: (col: string) => void;
  onPageChange: (p: number) => void;
}) {
  if (loading && !data) return <LoadingState label="Computing MVP vs. Statistical Z=1.65 replenishment..." />;
  if (error) return <ErrorState message={error} onRetry={onRetry} />;
  if (!data) return <EmptyState />;

  const c = getChartColors(theme);
  const s = data.summary;
  const tooltipStyle = {
    backgroundColor: c.surface,
    border: `1px solid ${c.border}`,
    borderRadius: 8,
    color: c.text,
    fontSize: 12,
  };

  const actionColor = (act: string) => {
    if (act.includes('URGENT')) return c.critical;
    if (act === 'EXPEDITE_OVERDUE_PO') return c.warning;
    if (act === 'REORDER_STANDARD') return c.blue;
    if (act === 'OK') return c.success;
    return c.muted;
  };

  const SortHeader = ({ col, label, align = 'left' }: { col: string; label: string; align?: 'left' | 'right' }) => (
    <th
      className={`cursor-pointer select-none ${align === 'right' ? 'text-right' : 'text-left'}`}
      onClick={() => onSortChange(col)}
    >
      <span className="inline-flex items-center gap-1">
        {label}
        <ArrowUpDown size={11} style={{ color: sortBy === col ? c.gold : c.muted }} />
      </span>
    </th>
  );

  return (
    <div className="space-y-6">
      {/* Honest Methodology Disclosure */}
      <div
        className="sw-card px-4 py-2.5 flex items-start gap-2.5 text-xs"
        style={{ borderLeft: `3px solid ${c.blue}` }}
      >
        <AlertCircle size={15} className="mt-0.5 shrink-0" style={{ color: c.blue }} />
        <span style={{ color: 'var(--text-secondary)' }}>
          <strong style={{ color: 'var(--text-primary)' }}>Planning Assumption &amp; Scope:</strong>{' '}
          {data.methodology_disclosure}
        </span>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <KpiCard
          label="MVP Buffer (7-Day Fixed)"
          value={`${fmtNum(s.mvp_total_order_units)} units`}
          subtext={`${s.mvp_reorder_count} SKUs · Est. cost ${fmtNum(s.mvp_total_order_cost, 2)}`}
          tooltip="Baseline 7-day fixed safety stock buffer across evaluated warehouse-SKU pairs."
        />
        <KpiCard
          label="Statistical (Z = 1.65)"
          value={`${fmtNum(s.adv_total_order_units)} units`}
          subtext={`${s.adv_reorder_count} SKUs · Est. cost ${fmtNum(s.adv_total_order_cost, 2)}`}
          tooltip="Incorporates daily demand standard deviation and completed-PO supplier lead-time variability."
          tone="gold"
        />
        <KpiCard
          label="Safety Stock Pool (MVP vs Stat)"
          value={`${fmtNum(s.mvp_total_safety_stock_units)} vs ${fmtNum(s.adv_total_safety_stock_units)}`}
          subtext={`Est. order cost diff: ${s.order_cost_diff >= 0 ? '+' : ''}${fmtNum(s.order_cost_diff, 2)}`}
          tooltip="Total safety-stock buffer units; lower spend is NOT automatically realized savings if stockout risk changes."
          tone="neutral"
        />
        <KpiCard
          label="Overdue Open POs"
          value={fmtNum(s.overdue_open_po_count)}
          subtext="Included in inv position; expedite if <= ROP"
          tooltip="Active OPEN or PARTIAL purchase orders past expected_delivery_date."
          tone={s.overdue_open_po_count > 0 ? 'warning' : 'success'}
        />
      </div>

      {/* Charts Row 1: By Warehouse & Replenishment Cost Comparison */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="sw-card p-4">
          <SectionHeader
            title="Suggested Order Units by Warehouse (MVP vs. Statistical)"
            subtitle="Comparison of proposed replenishment order quantities"
          />
          <div className="h-[250px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.by_warehouse}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="warehouse_code" tick={{ fill: c.muted, fontSize: 11 }} />
                <YAxis tick={{ fill: c.muted, fontSize: 11 }} />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="mvp_order_units" name="MVP (7d Buffer)" fill={c.blue} radius={[3, 3, 0, 0]} />
                <Bar dataKey="adv_order_units" name="Statistical (Z=1.65)" fill={c.gold} radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="sw-card p-4">
          <SectionHeader
            title="Estimated Replenishment Cost by Warehouse"
            subtitle="Proposed PO spend (not actual placed PO commitments)"
          />
          <div className="h-[250px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.by_warehouse}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="warehouse_code" tick={{ fill: c.muted, fontSize: 11 }} />
                <YAxis tick={{ fill: c.muted, fontSize: 11 }} tickFormatter={(v) => fmtCompact(v)} width={52} />
                <Tooltip contentStyle={tooltipStyle} formatter={(v: number) => fmtNum(v, 2)} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="mvp_order_cost" name="MVP Est. Cost" fill={c.blue} radius={[3, 3, 0, 0]} />
                <Bar dataKey="adv_order_cost" name="Statistical Est. Cost" fill={c.gold} radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Charts Row 2: Demand vs Available Stock & Stockout Risk Distribution */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 sw-card p-4">
          <SectionHeader
            title="Lead-Time Demand vs. Available Stock & Stat ROP"
            subtitle="Top 20 active pairs ranked by lead-time demand exposure"
          />
          <div className="h-[250px]">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data.demand_vs_available}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="sku" tick={{ fill: c.muted, fontSize: 10 }} interval={1} />
                <YAxis tick={{ fill: c.muted, fontSize: 11 }} />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="available_units" name="Available Stock" fill={c.success} radius={[3, 3, 0, 0]} />
                <Bar dataKey="lead_time_demand" name="Lead-Time Demand" fill={c.blue} radius={[3, 3, 0, 0]} />
                <Line type="monotone" dataKey="adv_rop_units" name="Statistical ROP" stroke={c.gold} strokeWidth={2} dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="sw-card p-4">
          <SectionHeader
            title="Action & Risk Mix"
            subtitle="Count of pairs by recommended action"
          />
          <div className="h-[250px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.stockout_risk_distribution} layout="vertical" margin={{ left: 16 }}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" horizontal={false} />
                <XAxis type="number" tick={{ fill: c.muted, fontSize: 11 }} />
                <YAxis type="category" dataKey="action" tick={{ fill: c.muted, fontSize: 9 }} width={142} />
                <Tooltip contentStyle={tooltipStyle} />
                <Bar dataKey="pairs" name="Pairs" radius={[0, 4, 4, 0]}>
                  {data.stockout_risk_distribution.map((row) => (
                    <Cell key={row.action} fill={actionColor(row.action)} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Product-Level Recommendations Table */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {ALL_ACTIONS.map((act) => {
              const active = actionFilter.includes(act);
              return (
                <button
                  key={act}
                  onClick={() =>
                    onActionFilterChange(
                      active ? actionFilter.filter((x) => x !== act) : [...actionFilter, act],
                    )
                  }
                  className="px-2.5 py-1 rounded text-[11px] font-medium cursor-pointer"
                  style={{
                    backgroundColor: active ? 'var(--accent-gold-soft)' : 'var(--bg-surface)',
                    border: `1px solid ${active ? 'var(--accent-gold)' : 'var(--border-subtle)'}`,
                    color: active ? 'var(--accent-gold)' : 'var(--text-secondary)',
                  }}
                >
                  {act}
                </button>
              );
            })}
          </div>
          <div className="relative">
            <Search size={13} className="absolute left-2.5 top-2.5" style={{ color: c.muted }} />
            <input
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Filter SKU or product..."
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
                <SortHeader col="warehouse_code" label="WH" />
                <SortHeader col="sku" label="SKU" />
                <SortHeader col="avg_daily_demand" label="Demand/d" align="right" />
                <SortHeader col="inventory_position_units" label="Inv Pos" align="right" />
                <SortHeader col="adv_safety_stock_units" label="Stat SS" align="right" />
                <SortHeader col="adv_rop_units" label="Stat ROP" align="right" />
                <SortHeader col="mvp_suggested_order_qty" label="MVP Qty" align="right" />
                <SortHeader col="adv_suggested_order_qty" label="Stat Qty" align="right" />
                <SortHeader col="adv_estimated_order_cost" label="Est. Cost" align="right" />
                <th>Action</th>
                <th>Decision Rationale</th>
              </tr>
            </thead>
            <tbody>
              {data.recommendations_table.items.length === 0 ? (
                <tr>
                  <td colSpan={11} className="text-center py-6" style={{ color: 'var(--text-secondary)' }}>
                    No replenishment items match the active filters.
                  </td>
                </tr>
              ) : (
                data.recommendations_table.items.map((r) => (
                  <tr key={`${r.warehouse_code}-${r.sku}`}>
                    <td className="font-medium">{r.warehouse_code}</td>
                    <td className="font-semibold" style={{ color: c.gold }}>{r.sku}</td>
                    <td className="text-right tabular-nums">{r.avg_daily_demand.toFixed(2)}</td>
                    <td className="text-right tabular-nums">{r.inventory_position_units}</td>
                    <td className="text-right tabular-nums">{r.adv_safety_stock_units.toFixed(1)}</td>
                    <td className="text-right tabular-nums">{r.adv_rop_units.toFixed(1)}</td>
                    <td className="text-right tabular-nums">{r.mvp_suggested_order_qty}</td>
                    <td className="text-right tabular-nums font-semibold">{r.adv_suggested_order_qty}</td>
                    <td className="text-right tabular-nums">{fmtNum(r.adv_estimated_order_cost, 2)}</td>
                    <td><StatusBadge label={r.adv_action} tone={actionTone(r.adv_action)} /></td>
                    <td className="text-xs min-w-[260px]" style={{ color: 'var(--text-secondary)' }}>
                      {r.reason}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
          <PaginationBar
            page={data.recommendations_table.page}
            totalPages={data.recommendations_table.total_pages}
            totalItems={data.recommendations_table.total}
            onPageChange={onPageChange}
          />
        </div>
      </div>

      {/* Overdue Open Purchase Orders */}
      {data.overdue_purchase_orders.length > 0 && (
        <div>
          <SectionHeader
            title="Active Overdue Purchase Orders"
            subtitle="Open/Partial POs past expected delivery date requiring supplier expediting"
          />
          <div className="sw-table-wrap">
            <table className="sw-table">
              <thead>
                <tr>
                  <th>PO Number</th>
                  <th>Warehouse</th>
                  <th>Supplier</th>
                  <th>Expected Delivery</th>
                  <th className="text-right">Days Overdue</th>
                  <th className="text-right">Open Qty</th>
                  <th className="text-right">Open Value</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {data.overdue_purchase_orders.map((po) => (
                  <tr key={po.po_number}>
                    <td className="font-semibold" style={{ color: c.gold }}>{po.po_number}</td>
                    <td>{po.warehouse_code}</td>
                    <td>{po.supplier_code} · {po.supplier_name}</td>
                    <td className="tabular-nums">{po.expected_delivery_date}</td>
                    <td className="text-right tabular-nums font-semibold" style={{ color: c.critical }}>
                      {po.days_overdue}d
                    </td>
                    <td className="text-right tabular-nums">{fmtNum(po.open_qty)}</td>
                    <td className="text-right tabular-nums">{fmtNum(po.open_value, 2)}</td>
                    <td><StatusBadge label={po.status} tone="warning" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
