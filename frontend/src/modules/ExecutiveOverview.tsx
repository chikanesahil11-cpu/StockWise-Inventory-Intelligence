import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ArrowRight } from 'lucide-react';
import { fmtCompact, fmtNum } from '../api';
import {
  actionTone,
  EmptyState,
  ErrorState,
  getChartColors,
  KpiCard,
  LoadingState,
  MobileTableHint,
  SectionHeader,
  StatusBadge,
} from '../components/UiPrimitives';
import type { ExecutiveOverviewResponse, ModuleId, ThemeMode } from '../types';

export function ExecutiveOverview({
  data,
  loading,
  error,
  theme,
  onRetry,
  onDrillWarehouse,
  onNavigate,
}: {
  data: ExecutiveOverviewResponse | null;
  loading: boolean;
  error: string | null;
  theme: ThemeMode;
  onRetry: () => void;
  onDrillWarehouse: (warehouseCode: string) => void;
  onNavigate: (module: ModuleId) => void;
}) {
  if (loading && !data) return <LoadingState label="Loading Executive Overview KPIs & trends..." />;
  if (error) return <ErrorState message={error} onRetry={onRetry} />;
  if (!data) return <EmptyState />;

  const c = getChartColors(theme);
  const k = data.kpis;
  const tooltipStyle = {
    backgroundColor: c.surface,
    border: `1px solid ${c.border}`,
    borderRadius: 10,
    color: c.text,
    fontSize: 12,
    boxShadow: '0 10px 26px rgba(0, 0, 0, 0.35)',
    backdropFilter: 'blur(12px)',
  };

  const abcColor = (cls: string) => {
    if (cls === 'A') return c.gold;
    if (cls === 'B') return c.blue;
    if (cls === 'C') return c.success;
    return c.critical;
  };

  const healthColor = (cls: string) => {
    if (cls === 'NORMAL_OR_FAST') return c.success;
    if (cls === 'STOCKOUT_CONSTRAINED_LOW_SALES') return c.blue;
    if (cls === 'SLOW_MOVING') return c.warning;
    return c.critical;
  };

  const healthLabel = (cls: string) => {
    if (cls === 'NORMAL_OR_FAST') return 'Normal / Fast';
    if (cls === 'STOCKOUT_CONSTRAINED_LOW_SALES') return 'Stockout Constrained';
    if (cls === 'SLOW_MOVING') return 'Slow Moving';
    if (cls === 'ZERO_SALES') return 'Zero Sales';
    return cls;
  };

  return (
    <div className="space-y-6">
      {/* Executive Question & Primary KPI Grid */}
      <div>
        <SectionHeader
          title="Executive Health Summary"
          subtitle={`Answers: "How healthy is the company's inventory position?" · As of ${data.as_of_date} (${data.lookback_days}d window)`}
          right={
            <StatusBadge
              label={k.scoped ? `Filtered Scope (${k.active_pairs} pairs)` : `Company-Wide (${k.active_pairs} pairs)`}
              tone={k.scoped ? 'blue' : 'gold'}
            />
          }
        />

        <div className="grid grid-cols-2 lg:grid-cols-5 gap-2.5 sm:gap-3">
          <KpiCard
            label="Inventory Valuation"
            value={fmtNum(k.inventory_value, 2)}
            subtext={`${k.active_pairs} active warehouse-SKU pairs`}
            tooltip="SUM(quantity_on_hand * unit_cost) materialized from ledger-reconciled daily snapshots."
            tone="gold"
          />
          <KpiCard
            label="On-Hand Units"
            value={fmtNum(k.on_hand_units)}
            subtext={`Reserved: ${fmtNum(k.reserved_units)} units`}
            tooltip="Physical stock in warehouse bins derived cumulatively from stock_movements."
          />
          <KpiCard
            label="Available-to-Sell"
            value={fmtNum(k.available_units)}
            subtext={`Sellable net of ${fmtNum(k.reserved_units)} reserved`}
            tooltip="Available = On-Hand minus active order allocations (Reserved Stock)."
            tone="success"
          />
          <KpiCard
            label="Inventory Position"
            value={fmtNum(k.inventory_position_units)}
            subtext={`Includes ${fmtNum(k.open_po_units)} open PO units`}
            tooltip="Inventory Position = On-Hand + Open POs - Reserved. Used as replenishment trigger threshold."
          />
          <KpiCard
            label="Avail. Stockout Rate"
            value={`${k.availability_stockout_rate_pct.toFixed(2)}%`}
            subtext={`Physical stockout: ${k.physical_stockout_rate_pct.toFixed(2)}%`}
            tooltip="Share of active warehouse-SKU pairs with Available = 0 vs Physical On-Hand = 0."
            tone={k.availability_stockout_rate_pct > 2 ? 'critical' : 'warning'}
          />
          <KpiCard
            label={`Turnover (${data.lookback_days}d Ann.)`}
            value={k.annualized_turnover !== null ? `${k.annualized_turnover.toFixed(2)}x` : '—'}
            subtext={`Period turn: ${k.period_turnover !== null ? `${k.period_turnover.toFixed(2)}x` : '—'}`}
            tooltip="Annualized Inventory Turnover = (Window COGS / Mean Daily Inventory) * (365 / Window Days)."
            tone="gold"
          />
          <KpiCard
            label="Days Inventory (DIO)"
            value={k.dio_days !== null ? `${k.dio_days.toFixed(1)} d` : '—'}
            subtext="Avg capital holding duration"
            tooltip="Days Inventory Outstanding = Window Days / Period Turnover."
          />
          <KpiCard
            label={`Window COGS (${data.lookback_days}d)`}
            value={fmtCompact(k.cogs)}
            subtext={`Avg daily inv: ${fmtCompact(k.avg_inventory_value)}`}
            tooltip="Strictly sums shipped_qty * unit_cost; excludes unfulfilled and cancelled orders."
          />
          <KpiCard
            label="Reorder Alerts"
            value={fmtNum(k.reorder_alerts_count)}
            subtext={`Z=1.65 ROP · +${fmtNum(k.expedite_alerts_count)} expedite`}
            tooltip="Pairs at or below Statistical Z=1.65 ROP threshold."
            tone={k.reorder_alerts_count > 0 ? 'warning' : 'success'}
          />
          <KpiCard
            label="Overdue Open POs"
            value={fmtNum(k.overdue_po_count)}
            subtext="Past expected delivery date"
            tooltip="Open/Partial POs with expected_delivery_date < as_of_date."
            tone={k.overdue_po_count > 0 ? 'critical' : 'success'}
          />
        </div>
      </div>

      {/* Primary Time Series: Inventory Valuation & Monthly Demand */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="sw-card p-5">
          <SectionHeader
            title="Inventory Valuation Trend"
            subtitle="Daily closing ledger valuation across active date range"
          />
          <div className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.valuation_trend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="swValGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={c.gold} stopOpacity={0.28} />
                    <stop offset="100%" stopColor={c.gold} stopOpacity={0.01} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="date"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: c.muted, fontSize: 11 }}
                  minTickGap={38}
                  dy={6}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: c.muted, fontSize: 11 }}
                  tickFormatter={(v) => fmtCompact(v)}
                  width={54}
                />
                <Tooltip
                  contentStyle={tooltipStyle}
                  cursor={{ stroke: c.border, strokeWidth: 1, strokeDasharray: '4 4' }}
                  formatter={(v: number) => [fmtNum(v, 2), 'Valuation']}
                />
                <Area
                  type="monotone"
                  dataKey="inventory_value"
                  stroke={c.gold}
                  strokeWidth={2}
                  fill="url(#swValGrad)"
                  activeDot={{ r: 4, fill: c.text, stroke: c.gold, strokeWidth: 2 }}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="sw-card p-5">
          <SectionHeader
            title="Monthly Demand Fulfillment Trend"
            subtitle="Shipped units vs. unfulfilled stockout demand"
          />
          <div className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.monthly_demand_trend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="swShipGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={c.blue} stopOpacity={0.95} />
                    <stop offset="100%" stopColor={c.blue} stopOpacity={0.45} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="year_month"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: c.muted, fontSize: 11 }}
                  dy={6}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: c.muted, fontSize: 11 }}
                  tickFormatter={(v) => fmtCompact(v)}
                  width={48}
                />
                <Tooltip
                  contentStyle={tooltipStyle}
                  cursor={{ fill: 'rgba(199, 208, 216, 0.06)' }}
                />
                <Legend wrapperStyle={{ fontSize: 11, paddingTop: 6 }} />
                <Bar
                  dataKey="shipped_units"
                  name="Shipped Units"
                  fill="url(#swShipGrad)"
                  radius={[4, 4, 0, 0]}
                  maxBarSize={22}
                />
                <Bar
                  dataKey="unfulfilled_units"
                  name="Unfulfilled (Stockout)"
                  fill={c.critical}
                  radius={[4, 4, 0, 0]}
                  maxBarSize={14}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Breakdowns: Warehouse Comparison, ABC Value & Stock Health */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="sw-card p-5">
          <SectionHeader
            title="Warehouse Inventory Comparison"
            subtitle="Click a bar to drill down to that warehouse"
          />
          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.warehouse_comparison} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="swWhGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={c.gold} stopOpacity={0.92} />
                    <stop offset="100%" stopColor={c.gold} stopOpacity={0.38} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="warehouse_code"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: c.muted, fontSize: 11 }}
                  dy={6}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: c.muted, fontSize: 11 }}
                  tickFormatter={(v) => fmtCompact(v)}
                  width={50}
                />
                <Tooltip
                  contentStyle={tooltipStyle}
                  cursor={{ fill: 'rgba(199, 208, 216, 0.06)' }}
                  formatter={(v: number) => [fmtNum(v, 2), 'Valuation']}
                />
                <Bar
                  dataKey="inventory_value"
                  fill="url(#swWhGrad)"
                  radius={[5, 5, 0, 0]}
                  maxBarSize={44}
                  cursor="pointer"
                  onClick={(entry) => {
                    if (entry?.warehouse_code) onDrillWarehouse(String(entry.warehouse_code));
                  }}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="sw-card p-5">
          <SectionHeader
            title="Valuation by ABC Class"
            subtitle="Closing stock exposure across annual consumption tiers"
          />
          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={data.abc_distribution}
                  dataKey="closing_inventory_value"
                  nameKey="abc_class"
                  innerRadius={52}
                  outerRadius={82}
                  paddingAngle={2}
                >
                  {data.abc_distribution.map((row) => (
                    <Cell key={row.abc_class} fill={abcColor(row.abc_class)} />
                  ))}
                </Pie>
                <Tooltip contentStyle={tooltipStyle} formatter={(v: number) => [fmtNum(v, 2), 'Closing Value']} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="sw-card p-5 min-w-0">
          <SectionHeader
            title="Stock Health Distribution"
            subtitle={`Observed demand classification (${data.lookback_days}d pairs)`}
          />
          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.stock_health} layout="vertical" margin={{ left: 4, right: 12, top: 4, bottom: 4 }}>
                <CartesianGrid stroke={c.grid} strokeDasharray="3 3" horizontal={false} />
                <XAxis
                  type="number"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: c.muted, fontSize: 11 }}
                />
                <YAxis
                  type="category"
                  dataKey="classification"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: c.muted, fontSize: 10.5 }}
                  tickFormatter={(v) => healthLabel(String(v))}
                  width={126}
                />
                <Tooltip
                  contentStyle={tooltipStyle}
                  cursor={{ fill: 'rgba(199, 208, 216, 0.06)' }}
                />
                <Bar dataKey="pairs" name="Warehouse-SKU Pairs" radius={[0, 4, 4, 0]} maxBarSize={20}>
                  {data.stock_health.map((row) => (
                    <Cell key={row.classification} fill={healthColor(row.classification)} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Executive Insights & Critical Alerts */}
      <div className="grid grid-cols-1 xl:grid-cols-5 gap-4">
        <div className="xl:col-span-2 space-y-3 min-w-0">
          <SectionHeader
            title="Executive Insights"
            subtitle="Rule-based interpretation of current KPI drivers"
            right={
              <button
                onClick={() => onNavigate('insights')}
                className="text-xs font-medium flex items-center gap-1 cursor-pointer hover:underline"
                style={{ color: 'var(--accent-platinum-strong)' }}
              >
                All Insights <ArrowRight size={13} />
              </button>
            }
          />
          {data.executive_insights.map((ins) => (
            <div key={ins.id} className="sw-card p-3.5 space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>
                  {ins.title}
                </span>
                <StatusBadge label={ins.severity} tone={actionTone(ins.severity)} />
              </div>
              <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                {ins.observation}
              </p>
              <div className="text-[11px] font-medium" style={{ color: 'var(--accent-platinum)' }}>
                Action: {ins.recommended_action}
              </div>
            </div>
          ))}
        </div>

        <div className="xl:col-span-3 min-w-0">
          <SectionHeader
            title="Critical Inventory & Replenishment Alerts"
            subtitle="Highest-priority replenishment triggers under Statistical Z=1.65"
            right={
              <button
                onClick={() => onNavigate('replenishment')}
                className="text-xs font-medium flex items-center gap-1 cursor-pointer hover:underline"
                style={{ color: 'var(--accent-platinum-strong)' }}
              >
                Open Replenishment <ArrowRight size={13} />
              </button>
            }
          />
          <MobileTableHint />
          <div className="sw-table-wrap">
            <table className="sw-table">
              <thead>
                <tr>
                  <th>Warehouse</th>
                  <th>SKU</th>
                  <th>Category</th>
                  <th className="text-right">Pos / ROP</th>
                  <th className="text-right">Order Qty</th>
                  <th className="text-right">Est. Cost</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {data.critical_alerts.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="text-center py-6" style={{ color: 'var(--text-secondary)' }}>
                      No active reorder or expedite alerts in the selected scope.
                    </td>
                  </tr>
                ) : (
                  data.critical_alerts.slice(0, 8).map((row) => (
                    <tr key={`${row.warehouse_code}-${row.sku}`} title={row.reason}>
                      <td className="font-medium">{row.warehouse_code}</td>
                      <td className="font-semibold" style={{ color: 'var(--accent-platinum-strong)' }}>
                        {row.sku}
                      </td>
                      <td>{row.category}</td>
                      <td className="text-right tabular-nums">
                        {row.inventory_position_units} / {row.adv_rop_units.toFixed(1)}
                      </td>
                      <td className="text-right tabular-nums font-medium">
                        {fmtNum(row.adv_suggested_order_qty)}
                      </td>
                      <td className="text-right tabular-nums">{fmtNum(row.adv_estimated_order_cost, 2)}</td>
                      <td>
                        <StatusBadge label={row.adv_action} tone={actionTone(row.adv_action)} />
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
