import type {
  AuthUser,
  CommitImportResponse,
  DatasetSource,
  DatasetStatusResponse,
  ExecutiveOverviewResponse,
  FilterMetadata,
  GlobalFilters,
  ImportSchemaMeta,
  InsightsResponse,
  InventoryIntelligenceResponse,
  LoginResponse,
  ReplenishmentResponse,
  SkuDetailResponse,
  StagedUploadResponse,
  SuppliersResponse,
  ValidateImportResponse,
} from './types';

export async function loginUser(email: string, password: string): Promise<AuthUser> {
  const res = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body.detail || `Authentication failed (${res.status})`);
  }
  return (body as LoginResponse).user;
}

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

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init);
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

export function getFilterMetadata(
  dataset: DatasetSource,
  signal?: AbortSignal,
): Promise<FilterMetadata> {
  return fetchJson<FilterMetadata>(`/api/filters${buildQuery({ dataset })}`, { signal });
}

export function getDatasetsStatus(signal?: AbortSignal): Promise<DatasetStatusResponse> {
  return fetchJson<DatasetStatusResponse>('/api/datasets', { signal });
}

export function resetImportedDataset(): Promise<{ reset: boolean; status: DatasetStatusResponse }> {
  return fetchJson<{ reset: boolean; status: DatasetStatusResponse }>('/api/datasets/reset', {
    method: 'POST',
  });
}

export function getImportSchema(signal?: AbortSignal): Promise<ImportSchemaMeta> {
  return fetchJson<ImportSchemaMeta>('/api/import/schema', { signal });
}

export function stageImportFile(file: File, datasetType: string): Promise<StagedUploadResponse> {
  const form = new FormData();
  form.append('file', file);
  form.append('dataset_type', datasetType);
  return fetchJson<StagedUploadResponse>('/api/import/stage', {
    method: 'POST',
    body: form,
  });
}

export function validateStagedImport(payload: {
  stage_id: string;
  dataset_type: string;
  sheet_name: string | null;
  mapping: Record<string, string>;
}): Promise<ValidateImportResponse> {
  return fetchJson<ValidateImportResponse>('/api/import/validate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function commitStagedImport(payload: {
  stage_id: string;
  validation_id: string;
}): Promise<CommitImportResponse> {
  return fetchJson<CommitImportResponse>('/api/import/commit', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export function getImportTemplateUrl(datasetType: string, fmt: 'csv' | 'xlsx'): string {
  return `/api/import/template/${encodeURIComponent(datasetType)}?fmt=${fmt}`;
}

export function getDataDictionaryUrl(fmt: 'csv' | 'json'): string {
  return `/api/import/data-dictionary?fmt=${fmt}`;
}

export function getImportErrorsUrl(validationId: string): string {
  return `/api/import/errors/${encodeURIComponent(validationId)}`;
}

export function getExecutiveOverview(
  filters: GlobalFilters,
  signal?: AbortSignal,
): Promise<ExecutiveOverviewResponse> {
  const qs = buildQuery({
    dataset: filters.dataset,
    start_date: filters.startDate,
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
    warehouses: filters.warehouses,
    categories: filters.categories,
    skus: filters.skus,
    suppliers: filters.suppliers,
  });
  return fetchJson<ExecutiveOverviewResponse>(`/api/executive-overview${qs}`, { signal });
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
    dataset: filters.dataset,
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
    warehouses: filters.warehouses,
    categories: filters.categories,
    skus: filters.skus,
    suppliers: filters.suppliers,
    abc_classes: opts.abcClasses,
    search: opts.search,
    sort_by: opts.sortBy,
    sort_dir: opts.sortDir,
    page: opts.page,
    page_size: opts.pageSize,
  });
  return fetchJson<InventoryIntelligenceResponse>(`/api/inventory-intelligence${qs}`, { signal });
}

export function getSkuDetail(
  sku: string,
  filters: GlobalFilters,
  signal?: AbortSignal,
): Promise<SkuDetailResponse> {
  const qs = buildQuery({
    dataset: filters.dataset,
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
  });
  return fetchJson<SkuDetailResponse>(
    `/api/inventory-intelligence/sku/${encodeURIComponent(sku)}${qs}`,
    { signal },
  );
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
    dataset: filters.dataset,
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
    warehouses: filters.warehouses,
    categories: filters.categories,
    skus: filters.skus,
    suppliers: filters.suppliers,
    actions: opts.actions,
    search: opts.search,
    sort_by: opts.sortBy,
    sort_dir: opts.sortDir,
    page: opts.page,
    page_size: opts.pageSize,
  });
  return fetchJson<ReplenishmentResponse>(`/api/replenishment${qs}`, { signal });
}

export function getSuppliers(
  filters: GlobalFilters,
  opts: { tiers?: string[]; search?: string },
  signal?: AbortSignal,
): Promise<SuppliersResponse> {
  const qs = buildQuery({
    dataset: filters.dataset,
    as_of_date: filters.asOfDate,
    suppliers: filters.suppliers,
    tiers: opts.tiers,
    search: opts.search,
  });
  return fetchJson<SuppliersResponse>(`/api/suppliers${qs}`, { signal });
}

export function getBusinessInsights(
  filters: GlobalFilters,
  signal?: AbortSignal,
): Promise<InsightsResponse> {
  const qs = buildQuery({
    dataset: filters.dataset,
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
    warehouses: filters.warehouses,
    categories: filters.categories,
    skus: filters.skus,
    suppliers: filters.suppliers,
  });
  return fetchJson<InsightsResponse>(`/api/insights${qs}`, { signal });
}

export function getCsvExportUrl(
  dataset: 'inventory' | 'replenishment' | 'suppliers',
  filters: GlobalFilters,
): string {
  const qs = buildQuery({
    dataset,
    dataset_source: filters.dataset,
    as_of_date: filters.asOfDate,
    lookback_days: filters.lookbackDays,
    warehouses: filters.warehouses,
    categories: filters.categories,
    skus: filters.skus,
    suppliers: filters.suppliers,
  });
  return `/api/exports/csv${qs}`;
}

export function getExcelExportUrl(filters: GlobalFilters): string {
  const qs = buildQuery({
    dataset_source: filters.dataset,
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
