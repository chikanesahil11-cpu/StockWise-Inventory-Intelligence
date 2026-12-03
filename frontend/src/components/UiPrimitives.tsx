import React from 'react';
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Info,
  RotateCcw,
  ShieldCheck,
} from 'lucide-react';
import type { ThemeMode } from '../types';

export function getChartColors(theme: ThemeMode) {
  if (theme === 'light') {
    return {
      gold: '#A98B4E',
      blue: '#4E729A',
      success: '#3E825E',
      warning: '#B57F2E',
      critical: '#B84D4D',
      text: '#20242B',
      muted: '#707782',
      grid: '#E2DED4',
      surface: '#FFFFFF',
      border: '#E2DED4',
    };
  }
  return {
    gold: '#D6B875',
    blue: '#8FA9C4',
    success: '#6EAD8A',
    warning: '#D9A65A',
    critical: '#D97979',
    text: '#F3F1EB',
    muted: '#A5ADB7',
    grid: '#232E3A',
    surface: '#131A22',
    border: '#293440',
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
  tone?: 'neutral' | 'gold' | 'success' | 'warning' | 'critical';
}) {
  const accentColor =
    tone === 'gold'
      ? 'var(--accent-gold)'
      : tone === 'success'
        ? 'var(--status-success)'
        : tone === 'warning'
          ? 'var(--status-warning)'
          : tone === 'critical'
            ? 'var(--status-critical)'
            : 'var(--border-subtle)';

  return (
    <div
      className="sw-card sw-card-hover p-4 flex flex-col justify-between min-h-[106px]"
      style={{ borderTop: `2px solid ${accentColor}` }}
    >
      <div className="flex items-center justify-between gap-2">
        <span
          className="text-[11px] font-semibold uppercase tracking-wider"
          style={{ color: 'var(--text-secondary)' }}
        >
          {label}
        </span>
        {tooltip && (
          <span
            title={tooltip}
            aria-label={tooltip}
            className="cursor-help opacity-75 hover:opacity-100"
            style={{ color: 'var(--text-secondary)' }}
          >
            <Info size={13} />
          </span>
        )}
      </div>
      <div
        className="text-xl sm:text-2xl font-semibold tabular-nums mt-1.5 tracking-tight"
        style={{ color: 'var(--text-primary)' }}
      >
        {value}
      </div>
      {subtext && (
        <div className="text-xs mt-1 tabular-nums" style={{ color: 'var(--text-secondary)' }}>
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
  tone?: 'neutral' | 'gold' | 'blue' | 'success' | 'warning' | 'critical';
}) {
  const styles: Record<string, { bg: string; color: string; border: string }> = {
    neutral: {
      bg: 'var(--bg-elevated)',
      color: 'var(--text-secondary)',
      border: 'var(--border-subtle)',
    },
    gold: {
      bg: 'var(--accent-gold-soft)',
      color: 'var(--accent-gold)',
      border: 'var(--accent-gold)',
    },
    blue: {
      bg: 'rgba(143, 169, 196, 0.14)',
      color: 'var(--accent-blue)',
      border: 'rgba(143, 169, 196, 0.35)',
    },
    success: {
      bg: 'rgba(110, 173, 138, 0.14)',
      color: 'var(--status-success)',
      border: 'rgba(110, 173, 138, 0.35)',
    },
    warning: {
      bg: 'rgba(217, 166, 90, 0.14)',
      color: 'var(--status-warning)',
      border: 'rgba(217, 166, 90, 0.35)',
    },
    critical: {
      bg: 'rgba(217, 121, 121, 0.14)',
      color: 'var(--status-critical)',
      border: 'rgba(217, 121, 121, 0.35)',
    },
  };
  const s = styles[tone] ?? styles.neutral;
  return (
    <span
      className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold tracking-wide whitespace-nowrap"
      style={{ backgroundColor: s.bg, color: s.color, border: `1px solid ${s.border}` }}
    >
      {label}
    </span>
  );
}

export function actionTone(
  action: string,
): 'neutral' | 'gold' | 'blue' | 'success' | 'warning' | 'critical' {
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
  if (action === 'A') return 'gold';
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
    <div className="flex flex-wrap items-end justify-between gap-3 mb-3">
      <div>
        <h2 className="text-base font-semibold tracking-tight" style={{ color: 'var(--text-primary)' }}>
          {title}
        </h2>
        {subtitle && (
          <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>
            {subtitle}
          </p>
        )}
      </div>
      {right}
    </div>
  );
}

export function SyntheticNoticeBanner({ notice, asOfDate }: { notice: string; asOfDate: string }) {
  return (
    <div
      className="sw-card px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
      style={{ borderLeft: '3px solid var(--accent-gold)' }}
    >
      <div className="flex items-center gap-2">
        <ShieldCheck size={15} style={{ color: 'var(--accent-gold)' }} />
        <span>
          <strong style={{ color: 'var(--accent-gold)' }}>SYNTHETIC DATA DISCLOSURE:</strong>{' '}
          <span style={{ color: 'var(--text-secondary)' }}>{notice}</span>
        </span>
      </div>
      <StatusBadge label={`Snapshot Anchor: ${asOfDate}`} tone="gold" />
    </div>
  );
}

export function LoadingState({ label = 'Computing ledger-reconciled analytics...' }: { label?: string }) {
  return (
    <div className="space-y-4 py-4">
      <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--text-secondary)' }}>
        <span
          className="inline-block w-2.5 h-2.5 rounded-full animate-pulse"
          style={{ backgroundColor: 'var(--accent-gold)' }}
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
          onClick={onRetry}
          className="px-3 py-1.5 rounded text-xs font-medium flex items-center gap-1.5 cursor-pointer"
          style={{
            backgroundColor: 'var(--bg-elevated)',
            border: '1px solid var(--accent-gold)',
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
          onClick={onReset}
          className="mt-2 px-3 py-1.5 rounded text-xs font-medium flex items-center gap-1.5 cursor-pointer"
          style={{
            backgroundColor: 'var(--bg-elevated)',
            border: '1px solid var(--accent-gold)',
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
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          className="px-2.5 py-1 rounded flex items-center gap-1 disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
          style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)', color: 'var(--text-primary)' }}
        >
          <ChevronLeft size={13} /> Prev
        </button>
        <button
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          className="px-2.5 py-1 rounded flex items-center gap-1 disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
          style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)', color: 'var(--text-primary)' }}
        >
          Next <ChevronRight size={13} />
        </button>
      </div>
    </div>
  );
}
