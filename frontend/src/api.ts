import type {
  ExecutiveOverviewResponse,
  FilterMetadata,
  GlobalFilters,
  InsightsResponse,
  InventoryIntelligenceResponse,
  ReplenishmentResponse,
  SkuDetailResponse,
  SuppliersResponse,
} from './types';

function buildQuery(params: Record<string, string | number | string[] | undefined | null>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val === undefined || val === null || val === '') return;
    if (Array.isArray(val)) {
      if (val.length > 0) sp.set(key, val.join(','));
    } else {
      sp.set(key, String(val));
    }
  });
  const q = sp.toString();
  return q ? `?${q}` : '';
}

async function fetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const resp = await fetch(url, { signal });
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const errBody = await resp.json();
      if (errBody?.detail) msg = errBody.detail;
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export function getFilterMetadata(signal?: AbortSignal): Promise<FilterMetadata> {
  return fetchJson<FilterMetadata>('/api/filters', signal);
}

export function getExecutiveOverview(
  filters: GlobalFilters,
  signal?: AbortSignal,
): Promise<ExecutiveOverviewResponse> {
  const qs = buildQuery({
    start_date: filters.startDate,
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
    warehouses: filters.warehouses,
    categories: filters.categories,
  });
  return fetchJson<ExecutiveOverviewResponse>(`/api/executive-overview${qs}`, signal);
}

export function getInventoryIntelligence(
  filters: GlobalFilters,
  opts: {
    abcClasses?: string[];
    search?: string;
    sortBy?: string;
    sortDir?: 'asc' | 'desc';
    page?: number;
    pageSize?: number;
  },
  signal?: AbortSignal,
): Promise<InventoryIntelligenceResponse> {
  const qs = buildQuery({
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
    warehouses: filters.warehouses,
    categories: filters.categories,
    abc_classes: opts.abcClasses,
    search: opts.search,
    sort_by: opts.sortBy,
    sort_dir: opts.sortDir,
    page: opts.page,
    page_size: opts.pageSize,
  });
  return fetchJson<InventoryIntelligenceResponse>(`/api/inventory-intelligence${qs}`, signal);
}

export function getSkuDetail(
  sku: string,
  filters: GlobalFilters,
  signal?: AbortSignal,
): Promise<SkuDetailResponse> {
  const qs = buildQuery({
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
  });
  return fetchJson<SkuDetailResponse>(`/api/inventory-intelligence/sku/${encodeURIComponent(sku)}${qs}`, signal);
}

export function getReplenishment(
  filters: GlobalFilters,
  opts: {
    actions?: string[];
    search?: string;
    sortBy?: string;
    sortDir?: 'asc' | 'desc';
    page?: number;
    pageSize?: number;
  },
  signal?: AbortSignal,
): Promise<ReplenishmentResponse> {
  const qs = buildQuery({
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
    warehouses: filters.warehouses,
    categories: filters.categories,
    actions: opts.actions,
    search: opts.search,
    sort_by: opts.sortBy,
    sort_dir: opts.sortDir,
    page: opts.page,
    page_size: opts.pageSize,
  });
  return fetchJson<ReplenishmentResponse>(`/api/replenishment${qs}`, signal);
}

export function getSuppliers(
  filters: GlobalFilters,
  opts: { tiers?: string[]; search?: string },
  signal?: AbortSignal,
): Promise<SuppliersResponse> {
  const qs = buildQuery({
    as_of_date: filters.asOfDate,
    tiers: opts.tiers,
    search: opts.search,
  });
  return fetchJson<SuppliersResponse>(`/api/suppliers${qs}`, signal);
}

export function getBusinessInsights(
  filters: GlobalFilters,
  signal?: AbortSignal,
): Promise<InsightsResponse> {
  const qs = buildQuery({
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
    warehouses: filters.warehouses,
    categories: filters.categories,
  });
  return fetchJson<InsightsResponse>(`/api/insights${qs}`, signal);
}

export function getCsvExportUrl(
  dataset: 'inventory' | 'replenishment' | 'suppliers',
  filters: GlobalFilters,
): string {
  const qs = buildQuery({
    dataset,
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
    warehouses: filters.warehouses,
    categories: filters.categories,
  });
  return `/api/exports/csv${qs}`;
}

export function getExcelExportUrl(filters: GlobalFilters): string {
  const qs = buildQuery({
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
  });
  return `/api/exports/excel${qs}`;
}

export function getPdfExportUrl(): string {
  return '/api/exports/pdf';
}

export function fmtNum(val: number | null | undefined, digits = 0): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  return val.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function fmtCompact(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  if (Math.abs(val) >= 1_000_000) return `${(val / 1_000_000).toFixed(2)}M`;
  if (Math.abs(val) >= 1_000) return `${(val / 1_000).toFixed(1)}K`;
  return fmtNum(val, 0);
}
