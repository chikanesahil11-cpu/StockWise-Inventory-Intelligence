import { useState } from 'react';
import { ArrowRight, CheckCircle2, Lightbulb } from 'lucide-react';
import {
  actionTone,
  EmptyState,
  ErrorState,
  LoadingState,
  SectionHeader,
  StatusBadge,
} from '../components/UiPrimitives';
import type { InsightsResponse, ModuleId } from '../types';

export function BusinessInsights({
  data,
  loading,
  error,
  onRetry,
  onNavigate,
}: {
  data: InsightsResponse | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onNavigate: (mod: ModuleId) => void;
}) {
  const [sevFilter, setSevFilter] = useState<string>('ALL');

  if (loading && !data) return <LoadingState label="Synthesizing rule-based business insights..." />;
  if (error) return <ErrorState message={error} onRetry={onRetry} />;
  if (!data) return <EmptyState />;

  const items =
    sevFilter === 'ALL'
      ? data.insights
      : data.insights.filter((i) => i.severity === sevFilter);

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Actionable Business Insights"
        subtitle={`Answers: "What should management investigate or improve?" · ${data.methodology_label}`}
        right={<StatusBadge label="Traceable Formula Rules" tone="gold" />}
      />

      <div className="flex flex-wrap items-center gap-2">
        {(['ALL', 'CRITICAL', 'WARNING', 'INFO'] as const).map((sev) => (
          <button
            key={sev}
            onClick={() => setSevFilter(sev)}
            className="px-3 py-1.5 rounded text-xs font-medium cursor-pointer"
            style={{
              backgroundColor: sevFilter === sev ? 'var(--accent-soft)' : 'var(--bg-surface)',
              border: `1px solid ${sevFilter === sev ? 'var(--border-hover)' : 'var(--border-subtle)'}`,
              color: sevFilter === sev ? 'var(--accent-platinum-strong)' : 'var(--text-secondary)',
            }}
          >
            {sev === 'ALL' ? `All Insights (${data.insights.length})` : sev}
          </button>
        ))}
      </div>

      {items.length === 0 ? (
        <EmptyState title="No insights at selected severity" subtitle="Switch severity filter to view all rules." />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {items.map((ins) => (
            <div key={ins.id} className="sw-card sw-card-hover p-5 flex flex-col justify-between gap-4">
              <div className="space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Lightbulb size={16} style={{ color: 'var(--accent-platinum)' }} />
                    <span className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-secondary)' }}>
                      {ins.category}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <StatusBadge label={ins.severity} tone={actionTone(ins.severity)} />
                    <StatusBadge label={ins.badge} tone="neutral" />
                  </div>
                </div>

                <h3 className="text-base font-semibold" style={{ color: 'var(--text-primary)' }}>
                  {ins.title}
                </h3>

                <div className="space-y-2 text-xs">
                  <div>
                    <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>1. Observation: </span>
                    <span style={{ color: 'var(--text-secondary)' }}>{ins.observation}</span>
                  </div>
                  <div className="sw-elevated p-2.5 tabular-nums">
                    <span className="font-semibold" style={{ color: 'var(--accent-platinum-strong)' }}>2. Supporting KPI / Evidence: </span>
                    <span style={{ color: 'var(--text-primary)' }}>{ins.evidence}</span>
                  </div>
                  <div>
                    <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>3. Business Impact: </span>
                    <span style={{ color: 'var(--text-secondary)' }}>{ins.business_impact}</span>
                  </div>
                  <div className="flex items-start gap-1.5 pt-0.5">
                    <CheckCircle2 size={14} className="mt-0.5 shrink-0" style={{ color: 'var(--status-success)' }} />
                    <div>
                      <span className="font-semibold" style={{ color: 'var(--status-success)' }}>4. Recommended Action: </span>
                      <span style={{ color: 'var(--text-primary)' }}>{ins.recommended_action}</span>
                    </div>
                  </div>
                </div>
              </div>

              <div
                className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t text-[11px]"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <StatusBadge label={`WH: ${ins.scope.warehouse_code}`} />
                  <StatusBadge label={`Cat: ${ins.scope.category}`} />
                  {ins.scope.sku && <StatusBadge label={ins.scope.sku} tone="platinum" />}
                  {ins.scope.supplier_code && <StatusBadge label={ins.scope.supplier_code} tone="blue" />}
                </div>
                <button
                  onClick={() => onNavigate(ins.target_module)}
                  className="font-semibold flex items-center gap-1 cursor-pointer hover:underline"
                  style={{ color: 'var(--accent-platinum-strong)' }}
                >
                  Inspect Module <ArrowRight size={12} />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
