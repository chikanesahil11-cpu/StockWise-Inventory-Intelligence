import React from 'react';
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Database,
  Info,
  RotateCcw,
  ShieldCheck,
} from 'lucide-react';
import type { ThemeMode } from '../types';

export function getChartColors(theme: ThemeMode) {
  if (theme === 'light') {
    return {
      gold: '#475569',
      blue: '#2D6B99',
      success: '#1E8A5E',
      warning: '#B57B20',
      critical: '#C74646',
      text: '#0F172A',
      muted: '#64748B',
      grid: 'rgba(15, 23, 42, 0.08)',
      surface: 'rgba(255, 255, 255, 0.96)',
      border: 'rgba(15, 23, 42, 0.12)',
      coolGrey: '#94A3B8',
    };
  }
  return {
    gold: '#C7D0D8',
    blue: '#7CB2D4',
    success: '#4EBC8B',
    warning: '#DFA955',
    critical: '#E57A7A',
    text: '#F2F4F7',
    muted: '#8C97A4',
    grid: 'rgba(255, 255, 255, 0.065)',
    surface: 'rgba(22, 27, 34, 0.95)',
    border: 'rgba(255, 255, 255, 0.12)',
    coolGrey: '#64707D',
  };
}

export function KpiCard({
  label,
  value,
  subtext,
  tooltip,
  tone = 'neutral',
}: {
  label: string;
  value: string;
  subtext?: string;
  tooltip?: string;
  tone?: 'neutral' | 'gold' | 'platinum' | 'success' | 'warning' | 'critical';
}) {
  const dotColor =
    tone === 'gold' || tone === 'platinum'
      ? 'var(--accent-platinum)'
      : tone === 'success'
        ? 'var(--status-success)'
        : tone === 'warning'
          ? 'var(--status-warning)'
          : tone === 'critical'
            ? 'var(--status-critical)'
            : null;

  return (
    <div className="sw-kpi-card px-3 sm:px-4 py-3 sm:py-3.5 flex flex-col justify-between min-h-[92px] sm:min-h-[104px]">
      <div className="flex items-center justify-between gap-1.5">
        <div className="flex items-center gap-1.5 min-w-0">
          {dotColor && (
            <span
              className="inline-block w-1.5 h-1.5 rounded-full shrink-0"
              style={{ backgroundColor: dotColor }}
              aria-hidden="true"
            />
          )}
          <span
            className="text-[10.5px] sm:text-[11px] font-medium uppercase tracking-[0.04em] leading-tight"
            style={{ color: 'var(--text-secondary)' }}
          >
            {label}
          </span>
        </div>
        {tooltip && (
          <button
            type="button"
            title={tooltip}
            aria-label={`${label}: ${tooltip}`}
            className="cursor-help opacity-55 hover:opacity-100 rounded p-0.5 shrink-0 transition-opacity"
            style={{ color: 'var(--text-secondary)' }}
          >
            <Info size={13} />
          </button>
        )}
      </div>
      <div
        className="sw-display text-[17px] sm:text-[24px] font-semibold tabular-nums mt-1.5 tracking-[-0.025em] leading-tight truncate"
        style={{ color: 'var(--text-primary)' }}
      >
        {value}
      </div>
      {subtext && (
        <div className="text-[10.5px] sm:text-[11px] mt-1 sm:mt-1.5 tabular-nums truncate" style={{ color: 'var(--text-secondary)' }}>
          {subtext}
        </div>
      )}
    </div>
  );
}

export function StatusBadge({
  label,
  tone = 'neutral',
}: {
  label: string;
  tone?: 'neutral' | 'gold' | 'platinum' | 'blue' | 'success' | 'warning' | 'critical';
}) {
  const styles: Record<string, { bg: string; color: string; border: string }> = {
    neutral: {
      bg: 'var(--bg-elevated)',
      color: 'var(--text-secondary)',
      border: 'var(--border-subtle)',
    },
    gold: {
      bg: 'var(--accent-soft)',
      color: 'var(--accent-platinum-strong)',
      border: 'var(--border-subtle)',
    },
    platinum: {
      bg: 'var(--accent-soft)',
      color: 'var(--accent-platinum-strong)',
      border: 'var(--border-subtle)',
    },
    blue: {
      bg: 'rgba(124, 178, 212, 0.12)',
      color: 'var(--status-info)',
      border: 'rgba(124, 178, 212, 0.24)',
    },
    success: {
      bg: 'rgba(78, 188, 139, 0.12)',
      color: 'var(--status-success)',
      border: 'rgba(78, 188, 139, 0.24)',
    },
    warning: {
      bg: 'rgba(223, 169, 85, 0.12)',
      color: 'var(--status-warning)',
      border: 'rgba(223, 169, 85, 0.24)',
    },
    critical: {
      bg: 'rgba(229, 122, 122, 0.12)',
      color: 'var(--status-critical)',
      border: 'rgba(229, 122, 122, 0.24)',
    },
  };
  const s = styles[tone] ?? styles.neutral;
  return (
    <span
      className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-medium tracking-wide whitespace-nowrap"
      style={{ backgroundColor: s.bg, color: s.color, border: `1px solid ${s.border}` }}
    >
      {label}
    </span>
  );
}

export function actionTone(
  action: string,
): 'neutral' | 'platinum' | 'blue' | 'success' | 'warning' | 'critical' {
  if (action.includes('URGENT') || action === 'CRITICAL' || action === 'HIGH_RISK' || action === 'DECLINING') {
    return 'critical';
  }
  if (action.includes('EXPEDITE') || action === 'WATCHLIST' || action === 'SLOW_MOVING') {
    return 'warning';
  }
  if (action === 'REORDER_STANDARD' || action === 'STOCKOUT_CONSTRAINED_LOW_SALES' || action === 'GOOD') {
    return 'blue';
  }
  if (action === 'EXCELLENT' || action === 'OK' || action === 'NORMAL_OR_FAST' || action === 'GROWING') {
    return 'success';
  }
  if (action === 'A') return 'platinum';
  return 'neutral';
}

export function SectionHeader({
  title,
  subtitle,
  right,
}: {
  title: string;
  subtitle?: string;
  right?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 mb-3.5">
      <div>
        <h2
          className="sw-display text-[15px] font-semibold tracking-[-0.015em]"
          style={{ color: 'var(--text-primary)' }}
        >
          {title}
        </h2>
        {subtitle && (
          <p className="text-[12px] mt-0.5" style={{ color: 'var(--text-secondary)' }}>
            {subtitle}
          </p>
        )}
      </div>
      {right}
    </div>
  );
}

export function SyntheticNoticeBanner({
  notice,
  asOfDate,
  datasetMode,
}: {
  notice: string;
  asOfDate: string;
  datasetMode: 'demo' | 'imported';
}) {
  const isImported = datasetMode === 'imported';
  return (
    <div
      className="rounded-lg px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-[11.5px]"
      style={{
        backgroundColor: 'var(--bg-surface)',
        border: '1px solid var(--border-subtle)',
      }}
    >
      <div className="flex items-start sm:items-center gap-2 min-w-0 flex-1">
        {isImported ? (
          <Database size={14} className="shrink-0 mt-0.5 sm:mt-0" style={{ color: 'var(--status-info)' }} />
        ) : (
          <ShieldCheck size={14} className="shrink-0 mt-0.5 sm:mt-0" style={{ color: 'var(--accent-platinum)' }} />
        )}
        <span className="leading-snug">
          <span
            className="font-semibold"
            style={{ color: isImported ? 'var(--status-info)' : 'var(--accent-platinum-strong)' }}
          >
            {isImported ? 'User Imported Dataset' : 'Synthetic Demo Data'}
          </span>
          <span style={{ color: 'var(--text-muted)' }}> · </span>
          <span style={{ color: 'var(--text-secondary)' }}>
            {isImported
              ? 'Analytics computed from validated uploads in isolated storage (demo dataset untouched).'
              : notice}
          </span>
        </span>
      </div>
      <StatusBadge label={`As of ${asOfDate}`} tone={isImported ? 'blue' : 'platinum'} />
    </div>
  );
}

export function MobileTableHint() {
  return (
    <div
      className="text-[11px] mb-1.5 flex items-center justify-end gap-1 sm:hidden"
      style={{ color: 'var(--text-muted)' }}
    >
      <span>Swipe table horizontally →</span>
    </div>
  );
}

export function UnavailableDatasetNotice({
  title,
  reason,
  onOpenImport,
}: {
  title: string;
  reason: string;
  onOpenImport?: () => void;
}) {
  return (
    <div
      className="sw-card p-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4"
      style={{ borderLeft: '3px solid var(--status-warning)' }}
    >
      <div className="space-y-1">
        <div className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>
          {title} — Unavailable on Active Imported Dataset
        </div>
        <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
          {reason}
        </div>
      </div>
      {onOpenImport && (
        <button
          type="button"
          onClick={onOpenImport}
          className="sw-btn px-3 py-1.5 rounded text-xs font-medium cursor-pointer shrink-0"
          style={{
            backgroundColor: 'var(--bg-elevated)',
            border: '1px solid var(--border-hover)',
            color: 'var(--text-primary)',
          }}
        >
          Import Required Data
        </button>
      )}
    </div>
  );
}

export function LoadingState({ label = 'Computing ledger-reconciled analytics...' }: { label?: string }) {
  return (
    <div className="space-y-4 py-4">
      <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--text-secondary)' }}>
        <span
          className="inline-block w-2.5 h-2.5 rounded-full animate-pulse"
          style={{ backgroundColor: 'var(--accent-platinum)' }}
        />
        {label}
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} className="sw-card p-4 h-[106px] animate-pulse opacity-60" />
        ))}
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="sw-card h-[300px] animate-pulse opacity-60" />
        <div className="sw-card h-[300px] animate-pulse opacity-60" />
      </div>
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div
      className="sw-card p-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4"
      style={{ borderLeft: '3px solid var(--status-critical)' }}
    >
      <div className="flex items-start gap-3">
        <AlertTriangle size={20} style={{ color: 'var(--status-critical)' }} />
        <div>
          <div className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>
            Unable to load analytical view
          </div>
          <div className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>
            {message}
          </div>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="sw-btn px-3 py-1.5 rounded text-xs font-medium flex items-center gap-1.5 cursor-pointer"
          style={{
            backgroundColor: 'var(--bg-elevated)',
            border: '1px solid var(--border-hover)',
            color: 'var(--text-primary)',
          }}
        >
          <RotateCcw size={13} /> Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  title = 'No matching records for active filters',
  subtitle = 'Try broadening your warehouse, category, or search criteria.',
  onReset,
}: {
  title?: string;
  subtitle?: string;
  onReset?: () => void;
}) {
  return (
    <div className="sw-card p-8 text-center flex flex-col items-center gap-2">
      <div className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>
        {title}
      </div>
      <div className="text-xs max-w-md" style={{ color: 'var(--text-secondary)' }}>
        {subtitle}
      </div>
      {onReset && (
        <button
          type="button"
          onClick={onReset}
          className="sw-btn mt-2 px-3 py-1.5 rounded text-xs font-medium flex items-center gap-1.5 cursor-pointer"
          style={{
            backgroundColor: 'var(--bg-elevated)',
            border: '1px solid var(--border-hover)',
            color: 'var(--text-primary)',
          }}
        >
          <RotateCcw size={13} /> Reset Filters
        </button>
      )}
    </div>
  );
}

export function PaginationBar({
  page,
  totalPages,
  totalItems,
  onPageChange,
}: {
  page: number;
  totalPages: number;
  totalItems: number;
  onPageChange: (p: number) => void;
}) {
  return (
    <div
      className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs border-t"
      style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
    >
      <span className="tabular-nums">
        Page <strong style={{ color: 'var(--text-primary)' }}>{page}</strong> of{' '}
        <strong style={{ color: 'var(--text-primary)' }}>{totalPages}</strong> ({totalItems.toLocaleString()} records)
      </span>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          className="sw-btn px-2.5 py-1 rounded flex items-center gap-1 disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
          style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)', color: 'var(--text-primary)' }}
        >
          <ChevronLeft size={13} /> Prev
        </button>
        <button
          type="button"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          className="sw-btn px-2.5 py-1 rounded flex items-center gap-1 disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
          style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)', color: 'var(--text-primary)' }}
        >
          Next <ChevronRight size={13} />
        </button>
      </div>
    </div>
  );
}
