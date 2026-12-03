import { useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ArrowUpDown, ChevronRight, Layers, Search, X } from 'lucide-react';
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
import type {
  InventoryIntelligenceResponse,
  SkuDetailResponse,
  ThemeMode,
} from '../types';

export function InventoryIntelligence({
  data,
  loading,
  error,
  theme,
  onRetry,
  selectedWarehouses,
  selectedCategories,
  abcFilter,
  onAbcFilterChange,
  search,
  onSearchChange,
  sortBy,
  sortDir,
  onSortChange,
  onPageChange,
  onDrillWarehouse,
  onDrillCategory,
  onResetDrill,
  skuDetail,
  onSelectSku,
  onCloseSku,
}: {
  data: InventoryIntelligenceResponse | null;
  loading: boolean;
  error: string | null;
  theme: ThemeMode;
  onRetry: () => void;
  selectedWarehouses: string[];
  selectedCategories: string[];
  abcFilter: string[];
  onAbcFilterChange: (cls: string[]) => void;
  search: string;
  onSearchChange: (q: string) => void;
  sortBy: string;
  sortDir: 'asc' | 'desc';
  onSortChange: (col: string) => void;
  onPageChange: (p: number) => void;
  onDrillWarehouse: (wh: string) => void;
  onDrillCategory: (cat: string) => void;
  onResetDrill: (level: 'company' | 'warehouse') => void;
  skuDetail: SkuDetailResponse | null;
  onSelectSku: (sku: string) => void;
  onCloseSku: () => void;
}) {
  const [diagTab, setDiagTab] = useState<'all' | 'dead' | 'slow' | 'constrained'>('all');

  if (loading && !data) return <LoadingState label="Computing ABC Pareto, FIFO ageing & SKU diagnostics..." />;
  if (error) return <ErrorState message={error} onRetry={onRetry} />;
  if (!data) return <EmptyState />;

  const c = getChartColors(theme);
  const tooltipStyle = {
    backgroundColor: c.surface,
    border: `1px solid ${c.border}`,
    borderRadius: 8,
    color: c.text,
    fontSize: 12,
  };

  const s = data.summary;
  const fproxy = data.fifo_reconciliation.proxy_source_units || {};
  const visibleRows = data.sku_table.items.filter((r) => {
    if (diagTab === 'dead') return r.potential_dead_stock;
    if (diagTab === 'slow') return r.demand_classification === 'SLOW_MOVING';
    if (diagTab === 'constrained') return r.demand_classification === 'STOCKOUT_CONSTRAINED_LOW_SALES';
    return true;
  });

  const SortHeader = ({ col, label, align = 'left' }: { col: string; label: string; align?: 'left' | 'right' }) => (
    <th
      className={`cursor-pointer select-none ${align === 'right' ? 'text-right' : 'text-left'}`}
      onClick={() => onSortChange(col)}
    >
      <span className="inline-flex items-center gap-1">
        {label}
        <ArrowUpDown size={11} style={{ color: sortBy === col ? c.gold : c.muted }} />
        {sortBy === col && <span className="text-[9px]">{sortDir === 'asc' ? '▲' : '▼'}</span>}
      </span>
    </th>
  );

  return (
    <div className="space-y-6">
      {/* Interactive Drill-Down Breadcrumb: Company -> Warehouse -> Category -> SKU */}
      <div className="sw-card px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-1.5">
          <Layers size={14} style={{ color: c.gold }} />
          <span className="font-semibold" style={{ color: 'var(--text-secondary)' }}>Drill Path:</span>
          <button
            onClick={() => onResetDrill('company')}
            className="font-semibold cursor-pointer hover:underline"
            style={{ color: selectedWarehouses.length === 0 ? c.gold : 'var(--text-primary)' }}
          >
            Company
          </button>
          <ChevronRight size={13} style={{ color: c.muted }} />
          <button
            onClick={() => onResetDrill('warehouse')}
            className="font-semibold cursor-pointer hover:underline"
            style={{ color: selectedWarehouses.length === 1 && selectedCategories.length === 0 ? c.gold : 'var(--text-primary)' }}
          >
            {selectedWarehouses.length > 0 ? selectedWarehouses.join(', ') : 'All Warehouses'}
          </button>
          <ChevronRight size={13} style={{ color: c.muted }} />
          <span className="font-semibold" style={{ color: selectedCategories.length > 0 ? c.gold : 'var(--text-secondary)' }}>
            {selectedCategories.length > 0 ? selectedCategories.join(', ') : 'All Categories'}
          </span>
          {skuDetail && (
            <>
              <ChevronRight size={13} style={{ color: c.muted }} />
              <StatusBadge label={skuDetail.sku} tone="gold" />
            </>
          )}
        </div>
        <span className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
          Click any warehouse/category bar or SKU row to drill down
        </span>
      </div>

      {/* Summary KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <KpiCard
          label="FIFO Reconciled Stock"
          value={fmtNum(s.fifo_total_units)}
          subtext={`${s.fifo_reconciled_pairs} pairs matched 100%`}
          tooltip="Replays stock_movements in chronological FIFO layers and reconciles 1:1 to snapshot on-hand units."
          tone="gold"
        />
        <KpiCard
          label="Potential Dead Stock"
          value={fmtNum(s.dead_stock_pairs)}
          subtext={`Locked value: ${fmtNum(s.dead_stock_value, 2)}`}
          tooltip="On-hand > 0, zero shipped sales in lookback window, and age >= 90 days."
          tone={s.dead_stock_pairs > 0 ? 'critical' : 'success'}
        />
        <KpiCard
          label="Slow-Moving Pairs"
          value={fmtNum(s.slow_moving_pairs)}
          subtext={`Zero-demand pairs: ${fmtNum(s.zero_demand_pairs)}`}
          tooltip="Average daily observed demand > 0 and < 0.35 units/day without stockout constraints."
          tone="warning"
        />
        <KpiCard
          label="Stockout-Constrained"
          value={fmtNum(s.stockout_constrained_pairs)}
          subtext="Low sales caused by unmet availability"
          tooltip="Low shipped velocity combined with unfulfilled_qty > 0 or >=10% zero-available days."
          tone="warning"
        />
      </div>

      {/* ABC Pareto & FIFO vs Approximate Ageing Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="sw-card p-4">
          <SectionHeader
            title="ABC Pareto Analysis (Annual Consumption Value)"
            subtitle="Top 40 positive-consumption SKUs with cumulative share curve"
          />
          <div className="h-[270px]">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data.abc_pareto.slice(0, 25)}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="sku" tick={{ fill: c.muted, fontSize: 10 }} interval={2} />
                <YAxis yAxisId="left" tick={{ fill: c.muted, fontSize: 11 }} tickFormatter={(v) => fmtCompact(v)} width={52} />
                <YAxis yAxisId="right" orientation="right" domain={[0, 100]} tick={{ fill: c.muted, fontSize: 11 }} unit="%" width={42} />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar yAxisId="left" dataKey="consumption_value" name="Consumption Value" fill={c.gold} radius={[3, 3, 0, 0]} />
                <Line yAxisId="right" type="monotone" dataKey="cumulative_value_pct" name="Cumulative %" stroke={c.blue} strokeWidth={2} dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="sw-card p-4">
          <SectionHeader
            title="FIFO Ledger Ageing vs. Approximate Last-Receipt"
            subtitle={`Proxy inflows without PO lot date: Returns=${fproxy.RETURN_RESTOCKABLE_PROXY || 0}, Adj=${fproxy.ADJUSTMENT_IN_PROXY || 0}`}
          />
          <div className="h-[270px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.ageing_comparison}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="ageing_bucket" tick={{ fill: c.muted, fontSize: 10 }} />
                <YAxis tick={{ fill: c.muted, fontSize: 11 }} tickFormatter={(v) => fmtCompact(v)} width={54} />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="fifo_value" name="Exact FIFO Value" fill={c.gold} radius={[3, 3, 0, 0]} />
                <Bar dataKey="approx_last_receipt_value" name="Approx. Last-Receipt Value" fill={c.blue} radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Warehouse & Category Capital Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="sw-card p-4">
          <SectionHeader
            title="Warehouse Stockout & Capital Profile"
            subtitle="Click a bar to scope to one warehouse"
          />
          <div className="h-[225px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.warehouse_breakdown}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="warehouse_code" tick={{ fill: c.muted, fontSize: 11 }} />
                <YAxis tick={{ fill: c.muted, fontSize: 11 }} tickFormatter={(v) => fmtCompact(v)} width={52} />
                <Tooltip contentStyle={tooltipStyle} />
                <Bar
                  dataKey="inventory_value"
                  name="Closing Valuation"
                  fill={c.gold}
                  radius={[4, 4, 0, 0]}
                  cursor="pointer"
                  onClick={(entry) => entry?.warehouse_code && onDrillWarehouse(String(entry.warehouse_code))}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="sw-card p-4">
          <SectionHeader
            title="Category Inventory Distribution"
            subtitle="Click a bar to drill down to one category"
          />
          <div className="h-[225px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.category_breakdown}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="category" tick={{ fill: c.muted, fontSize: 10 }} />
                <YAxis tick={{ fill: c.muted, fontSize: 11 }} tickFormatter={(v) => fmtCompact(v)} width={52} />
                <Tooltip contentStyle={tooltipStyle} />
                <Bar
                  dataKey="inventory_value"
                  name="Category Valuation"
                  fill={c.blue}
                  radius={[4, 4, 0, 0]}
                  cursor="pointer"
                  onClick={(entry) => entry?.category && onDrillCategory(String(entry.category))}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* SKU Analytical Table + Inspector */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ['all', 'All SKUs'],
                ['dead', 'Dead Stock Candidates'],
                ['slow', 'Slow Moving'],
                ['constrained', 'Stockout Constrained'],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                onClick={() => setDiagTab(id)}
                className="px-3 py-1.5 rounded text-xs font-medium cursor-pointer"
                style={{
                  backgroundColor: diagTab === id ? 'var(--accent-soft)' : 'var(--bg-surface)',
                  border: `1px solid ${diagTab === id ? 'var(--border-hover)' : 'var(--border-subtle)'}`,
                  color: diagTab === id ? 'var(--accent-platinum-strong)' : 'var(--text-secondary)',
                }}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {(['A', 'B', 'C', 'ZERO_CONSUMPTION'] as const).map((cls) => {
              const active = abcFilter.includes(cls);
              return (
                <button
                  key={cls}
                  onClick={() =>
                    onAbcFilterChange(
                      active ? abcFilter.filter((x) => x !== cls) : [...abcFilter, cls],
                    )
                  }
                  className="px-2.5 py-1 rounded text-[11px] font-semibold cursor-pointer"
                  style={{
                    backgroundColor: active ? 'var(--accent-soft)' : 'var(--bg-surface)',
                    border: `1px solid ${active ? 'var(--border-hover)' : 'var(--border-subtle)'}`,
                    color: active ? 'var(--accent-platinum-strong)' : 'var(--text-secondary)',
                  }}
                >
                  {cls === 'ZERO_CONSUMPTION' ? 'Zero Cons.' : `Class ${cls}`}
                </button>
              );
            })}
            <div className="relative">
              <Search size={13} className="absolute left-2.5 top-2.5" style={{ color: c.muted }} />
              <input
                value={search}
                onChange={(e) => onSearchChange(e.target.value)}
                placeholder="Search SKU or name..."
                className="pl-8 pr-3 py-1.5 rounded text-xs outline-none"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-primary)',
                }}
              />
            </div>
          </div>
        </div>

        <div className="sw-table-wrap">
          <table className="sw-table">
            <thead>
              <tr>
                <SortHeader col="warehouse_code" label="WH" />
                <SortHeader col="sku" label="SKU" />
                <th>Product</th>
                <th>Category</th>
                <th>ABC</th>
                <SortHeader col="on_hand_units" label="On-Hand" align="right" />
                <SortHeader col="available_units" label="Available" align="right" />
                <SortHeader col="inventory_value" label="Valuation" align="right" />
                <SortHeader col="annualized_turnover" label="ITR (x)" align="right" />
                <th>Demand Health</th>
                <th>Approx Age</th>
              </tr>
            </thead>
            <tbody>
              {visibleRows.length === 0 ? (
                <tr>
                  <td colSpan={11} className="text-center py-6" style={{ color: 'var(--text-secondary)' }}>
                    No SKU rows match the current filter or diagnostic slice on this page.
                  </td>
                </tr>
              ) : (
                visibleRows.map((r) => (
                  <tr
                    key={`${r.warehouse_code}-${r.sku}`}
                    onClick={() => onSelectSku(r.sku)}
                    className="cursor-pointer"
                  >
                    <td className="font-medium">{r.warehouse_code}</td>
                    <td className="font-semibold" style={{ color: c.gold }}>{r.sku}</td>
                    <td className="max-w-[180px] truncate">{r.product_name}</td>
                    <td>{r.category}</td>
                    <td><StatusBadge label={r.abc_class} tone={actionTone(r.abc_class)} /></td>
                    <td className="text-right tabular-nums">{fmtNum(r.on_hand_units)}</td>
                    <td className="text-right tabular-nums">{fmtNum(r.available_units)}</td>
                    <td className="text-right tabular-nums font-medium">{fmtNum(r.inventory_value, 2)}</td>
                    <td className="text-right tabular-nums">
                      {r.annualized_turnover !== null ? r.annualized_turnover.toFixed(1) : '—'}
                    </td>
                    <td><StatusBadge label={r.demand_classification} tone={actionTone(r.demand_classification)} /></td>
                    <td className="text-xs" style={{ color: 'var(--text-secondary)' }}>{r.ageing_bucket_approx}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
          <PaginationBar
            page={data.sku_table.page}
            totalPages={data.sku_table.total_pages}
            totalItems={data.sku_table.total}
            onPageChange={onPageChange}
          />
        </div>

        {/* SKU Drill-Down Inspector Card */}
        {skuDetail && (
          <div className="sw-card p-4 space-y-3" style={{ borderLeft: `3px solid ${c.gold}` }}>
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-xs uppercase tracking-wider font-semibold" style={{ color: c.gold }}>
                  SKU Network Drill-Down · {skuDetail.sku}
                </div>
                <h3 className="text-base font-semibold mt-0.5">{skuDetail.product_name}</h3>
                <div className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                  {skuDetail.category} &middot; {skuDetail.sub_category} &middot; ABC Class:{' '}
                  <strong>{skuDetail.abc?.abc_class || '—'}</strong> &middot; Annualized ITR:{' '}
                  <strong>
                    {skuDetail.turnover?.annualized_turnover !== null && skuDetail.turnover?.annualized_turnover !== undefined
                      ? `${skuDetail.turnover.annualized_turnover.toFixed(2)}x`
                      : '—'}
                  </strong>{' '}
                  &middot; DIO: <strong>{skuDetail.turnover?.dio_days ?? '—'}d</strong>
                </div>
              </div>
              <button
                onClick={onCloseSku}
                className="p-1.5 rounded cursor-pointer"
                style={{ backgroundColor: 'var(--bg-elevated)', color: 'var(--text-secondary)' }}
              >
                <X size={15} />
              </button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {skuDetail.warehouse_positions.map((wp) => {
                const rep = skuDetail.replenishment.find((r) => r.warehouse_code === wp.warehouse_code);
                const tr = skuDetail.demand_trends.find((t) => t.warehouse_code === wp.warehouse_code);
                return (
                  <div key={wp.warehouse_code} className="sw-elevated p-3 space-y-1 text-xs">
                    <div className="flex items-center justify-between">
                      <strong style={{ color: c.gold }}>{wp.warehouse_code}</strong>
                      {rep && <StatusBadge label={rep.adv_action} tone={actionTone(rep.adv_action)} />}
                    </div>
                    <div className="tabular-nums">
                      On-Hand: <strong>{wp.on_hand_units}</strong> | Avail: <strong>{wp.available_units}</strong> | Open PO: <strong>{wp.open_po_units}</strong>
                    </div>
                    <div className="tabular-nums" style={{ color: 'var(--text-secondary)' }}>
                      Valuation: {fmtNum(wp.inventory_value, 2)} | Stat ROP: {rep ? rep.adv_rop_units.toFixed(1) : '—'}
                    </div>
                    {tr && (
                      <div style={{ color: 'var(--text-secondary)' }}>
                        Health: {tr.demand_classification} ({tr.trend_classification})
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      <div className="text-[11px] px-1" style={{ color: 'var(--text-secondary)' }}>
        <strong>Ageing Disclosure:</strong> {data.ageing_limitation_note}
      </div>
    </div>
  );
}
