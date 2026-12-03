import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import {
  BarChart3,
  Boxes,
  ChevronDown,
  Database,
  Download,
  FileSpreadsheet,
  FileText,
  Lightbulb,
  LogOut,
  Menu,
  Moon,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Sun,
  Truck,
  Upload,
  X,
} from 'lucide-react';
import {
  getBusinessInsights,
  getCsvExportUrl,
  getDatasetsStatus,
  getExcelExportUrl,
  getExecutiveOverview,
  getFilterMetadata,
  getInventoryIntelligence,
  getPdfExportUrl,
  getReplenishment,
  getSkuDetail,
  getSuppliers,
} from './api';
import { AmbientGlow } from './components/AmbientGlow';
import {
  ErrorState,
  LoadingState,
  SyntheticNoticeBanner,
  UnavailableDatasetNotice,
} from './components/UiPrimitives';
import { ExecutiveOverview } from './modules/ExecutiveOverview';
import { LoginView } from './modules/LoginView';
import type {
  AuthUser,
  DatasetSource,
  DatasetStatusResponse,
  ExecutiveOverviewResponse,
  FilterMetadata,
  GlobalFilters,
  InsightsResponse,
  InventoryIntelligenceResponse,
  ModuleId,
  ReplenishmentResponse,
  SkuDetailResponse,
  SuppliersResponse,
  ThemeMode,
} from './types';

const InventoryIntelligence = lazy(() =>
  import('./modules/InventoryIntelligence').then((m) => ({ default: m.InventoryIntelligence })),
);
const ReplenishmentIntelligence = lazy(() =>
  import('./modules/ReplenishmentIntelligence').then((m) => ({
    default: m.ReplenishmentIntelligence,
  })),
);
const SupplierAnalytics = lazy(() =>
  import('./modules/SupplierAnalytics').then((m) => ({ default: m.SupplierAnalytics })),
);
const BusinessInsights = lazy(() =>
  import('./modules/BusinessInsights').then((m) => ({ default: m.BusinessInsights })),
);
const ImportDataView = lazy(() =>
  import('./modules/ImportDataView').then((m) => ({ default: m.ImportDataView })),
);

const NAV_ITEMS: { id: ModuleId; label: string; icon: typeof BarChart3 }[] = [
  { id: 'executive', label: 'Executive Overview', icon: BarChart3 },
  { id: 'inventory', label: 'Inventory Intelligence', icon: Boxes },
  { id: 'replenishment', label: 'Replenishment Intelligence', icon: RefreshCw },
  { id: 'suppliers', label: 'Supplier & Procurement', icon: Truck },
  { id: 'insights', label: 'Business Insights', icon: Lightbulb },
  { id: 'import', label: 'Import Data', icon: Upload },
];

function loadInitialTheme(): ThemeMode {
  try {
    const saved = localStorage.getItem('stockwise_theme');
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {
    // ignore storage errors
  }
  return 'dark';
}

function loadInitialUser(): AuthUser | null {
  try {
    const raw =
      localStorage.getItem('stockwise_auth_user') ||
      sessionStorage.getItem('stockwise_auth_user');
    if (raw) {
      const parsed = JSON.parse(raw) as AuthUser;
      if (parsed && parsed.email) return parsed;
    }
  } catch {
    // ignore storage errors
  }
  return null;
}

export function App() {
  const [theme, setTheme] = useState<ThemeMode>(loadInitialTheme);
  const [authUser, setAuthUser] = useState<AuthUser | null>(loadInitialUser);
  const [activeModule, setActiveModule] = useState<ModuleId>('executive');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false);

  const handleAuthenticated = (user: AuthUser, remember: boolean) => {
    setAuthUser(user);
    try {
      if (remember) {
        localStorage.setItem('stockwise_auth_user', JSON.stringify(user));
        sessionStorage.removeItem('stockwise_auth_user');
      } else {
        sessionStorage.setItem('stockwise_auth_user', JSON.stringify(user));
        localStorage.removeItem('stockwise_auth_user');
      }
    } catch {
      // ignore storage errors
    }
  };

  const handleLogout = () => {
    setAuthUser(null);
    setMobileMenuOpen(false);
    try {
      localStorage.removeItem('stockwise_auth_user');
      sessionStorage.removeItem('stockwise_auth_user');
    } catch {
      // ignore storage errors
    }
  };

  const [datasetStatus, setDatasetStatus] = useState<DatasetStatusResponse | null>(null);
  const [meta, setMeta] = useState<FilterMetadata | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);

  const [filters, setFilters] = useState<GlobalFilters>({
    dataset: 'demo',
    startDate: '2025-01-01',
    asOfDate: '2025-12-31',
    lookbackDays: 90,
    warehouses: [],
    categories: [],
    skus: [],
    suppliers: [],
  });

  // Module-specific interactive states
  const [invAbcFilter, setInvAbcFilter] = useState<string[]>([]);
  const [invSearch, setInvSearch] = useState('');
  const [invSort, setInvSort] = useState<{ by: string; dir: 'asc' | 'desc' }>({
    by: 'inventory_value',
    dir: 'desc',
  });
  const [invPage, setInvPage] = useState(1);
  const [selectedSku, setSelectedSku] = useState<string | null>(null);
  const [skuDetail, setSkuDetail] = useState<SkuDetailResponse | null>(null);

  const [repActions, setRepActions] = useState<string[]>([]);
  const [repSearch, setRepSearch] = useState('');
  const [repSort, setRepSort] = useState<{ by: string; dir: 'asc' | 'desc' }>({
    by: 'adv_estimated_order_cost',
    dir: 'desc',
  });
  const [repPage, setRepPage] = useState(1);

  const [supTiers, setSupTiers] = useState<string[]>([]);
  const [supSearch, setSupSearch] = useState('');

  // Data caches per module
  const [execData, setExecData] = useState<ExecutiveOverviewResponse | null>(null);
  const [invData, setInvData] = useState<InventoryIntelligenceResponse | null>(null);
  const [repData, setRepData] = useState<ReplenishmentResponse | null>(null);
  const [supData, setSupData] = useState<SuppliersResponse | null>(null);
  const [insData, setInsData] = useState<InsightsResponse | null>(null);

  const [loading, setLoading] = useState<Record<ModuleId, boolean>>({
    executive: false,
    inventory: false,
    replenishment: false,
    suppliers: false,
    insights: false,
    import: false,
  });
  const [errors, setErrors] = useState<Record<ModuleId, string | null>>({
    executive: null,
    inventory: null,
    replenishment: null,
    suppliers: null,
    insights: null,
    import: null,
  });
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    try {
      localStorage.setItem('stockwise_theme', theme);
    } catch {
      // ignore storage errors
    }
  }, [theme]);

  useEffect(() => {
    const ctrl = new AbortController();
    getDatasetsStatus(ctrl.signal).then(setDatasetStatus).catch(() => {});
    return () => ctrl.abort();
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    setMetaError(null);
    getFilterMetadata(filters.dataset, ctrl.signal)
      .then((m) => {
        setMeta(m);
        setFilters((prev) => ({
          ...prev,
          startDate: m.min_date || prev.startDate,
          asOfDate: m.max_date || prev.asOfDate,
          warehouses: [],
          categories: [],
          skus: [],
          suppliers: [],
        }));
      })
      .catch((err) => {
        if (!ctrl.signal.aborted) setMetaError(err.message || 'Failed to load dataset metadata');
      });
    return () => ctrl.abort();
  }, [filters.dataset, reloadTick]);

  const loadActiveModule = useCallback(
    (mod: ModuleId, signal: AbortSignal) => {
      if (mod === 'import') return;
      setLoading((p) => ({ ...p, [mod]: true }));
      setErrors((p) => ({ ...p, [mod]: null }));

      let req: Promise<void>;
      if (mod === 'executive') {
        req = getExecutiveOverview(filters, signal).then(setExecData);
      } else if (mod === 'inventory') {
        req = getInventoryIntelligence(
          filters,
          {
            abcClasses: invAbcFilter,
            search: invSearch,
            sortBy: invSort.by,
            sortDir: invSort.dir,
            page: invPage,
            pageSize: 15,
          },
          signal,
        ).then(setInvData);
      } else if (mod === 'replenishment') {
        req = getReplenishment(
          filters,
          {
            actions: repActions,
            search: repSearch,
            sortBy: repSort.by,
            sortDir: repSort.dir,
            page: repPage,
            pageSize: 15,
          },
          signal,
        ).then(setRepData);
      } else if (mod === 'suppliers') {
        req = getSuppliers(filters, { tiers: supTiers, search: supSearch }, signal).then(setSupData);
      } else {
        req = getBusinessInsights(filters, signal).then(setInsData);
      }

      req
        .catch((err) => {
          if (!signal.aborted) {
            setErrors((p) => ({ ...p, [mod]: err.message || 'API error' }));
          }
        })
        .finally(() => {
          if (!signal.aborted) {
            setLoading((p) => ({ ...p, [mod]: false }));
          }
        });
    },
    [
      filters,
      invAbcFilter,
      invSearch,
      invSort,
      invPage,
      repActions,
      repSearch,
      repSort,
      repPage,
      supTiers,
      supSearch,
    ],
  );

  useEffect(() => {
    const ctrl = new AbortController();
    loadActiveModule(activeModule, ctrl.signal);
    return () => ctrl.abort();
  }, [activeModule, loadActiveModule, reloadTick]);

  useEffect(() => {
    if (!selectedSku) {
      setSkuDetail(null);
      return;
    }
    const ctrl = new AbortController();
    getSkuDetail(selectedSku, filters, ctrl.signal)
      .then(setSkuDetail)
      .catch(() => {
        if (!ctrl.signal.aborted) setSkuDetail(null);
      });
    return () => ctrl.abort();
  }, [selectedSku, filters]);

  const switchDataset = (next: DatasetSource) => {
    if (next === 'imported' && !datasetStatus?.imported.available) {
      setActiveModule('import');
      return;
    }
    setSelectedSku(null);
    setInvPage(1);
    setRepPage(1);
    setFilters((p) => ({
      ...p,
      dataset: next,
      warehouses: [],
      categories: [],
      skus: [],
      suppliers: [],
    }));
  };

  const toggleWarehouse = (wh: string) => {
    setInvPage(1);
    setRepPage(1);
    setFilters((prev) => ({
      ...prev,
      warehouses: prev.warehouses.includes(wh)
        ? prev.warehouses.filter((w) => w !== wh)
        : [...prev.warehouses, wh],
    }));
  };

  const toggleCategory = (cat: string) => {
    setInvPage(1);
    setRepPage(1);
    setFilters((prev) => ({
      ...prev,
      categories: prev.categories.includes(cat)
        ? prev.categories.filter((c) => c !== cat)
        : [...prev.categories, cat],
    }));
  };

  const resetAllFilters = () => {
    setInvAbcFilter([]);
    setInvSearch('');
    setInvPage(1);
    setRepActions([]);
    setRepSearch('');
    setRepPage(1);
    setSupTiers([]);
    setSupSearch('');
    setSelectedSku(null);
    setFilters((prev) => ({
      ...prev,
      startDate: meta?.min_date || '2025-01-01',
      asOfDate: meta?.max_date || '2025-12-31',
      lookbackDays: 90,
      warehouses: [],
      categories: [],
      skus: [],
      suppliers: [],
    }));
  };

  const hasCustomFilters =
    filters.warehouses.length > 0 ||
    filters.categories.length > 0 ||
    filters.skus.length > 0 ||
    filters.suppliers.length > 0 ||
    filters.lookbackDays !== 90 ||
    (meta?.max_date ? filters.asOfDate !== meta.max_date : false) ||
    (meta?.min_date ? filters.startDate !== meta.min_date : false);

  const csvDataset =
    activeModule === 'replenishment'
      ? 'replenishment'
      : activeModule === 'suppliers'
        ? 'suppliers'
        : 'inventory';

  const activeNavMeta = NAV_ITEMS.find((n) => n.id === activeModule) ?? NAV_ITEMS[0];
  const analyticsNav = NAV_ITEMS.filter((n) => n.id !== 'import');
  const dataNav = NAV_ITEMS.filter((n) => n.id === 'import');

  const activeFilterBadgeCount =
    filters.warehouses.length +
    filters.categories.length +
    filters.skus.length +
    filters.suppliers.length +
    (filters.lookbackDays !== 90 ? 1 : 0);

  if (!authUser) {
    return (
      <LoginView
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
        onAuthenticated={handleAuthenticated}
      />
    );
  }

  return (
    <>
      <AmbientGlow />
      <div className="sw-shell min-h-screen flex flex-col lg:flex-row">
        {mobileMenuOpen && (
          <div
            className="fixed inset-0 z-30 bg-black/60 backdrop-blur-[2px] lg:hidden"
            onClick={() => setMobileMenuOpen(false)}
            aria-hidden="true"
          />
        )}
        {/* Sidebar Navigation */}
        <aside
          className={`fixed inset-y-0 left-0 z-40 w-[248px] shrink-0 transform transition-transform duration-200 lg:static lg:translate-x-0 flex flex-col justify-between border-r ${
            mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
          }`}
          style={{
            backgroundColor: 'var(--bg-sidebar)',
            borderColor: 'var(--border-subtle)',
          }}
        >
          <div className="p-4 space-y-6">
            {/* Bespoke Brand Identity */}
            <div className="flex items-center justify-between px-1">
              <div className="flex items-center gap-2.5">
                <div
                  className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0"
                  style={{
                    backgroundColor: 'var(--bg-elevated)',
                    border: '1px solid var(--border-hover)',
                    boxShadow: 'var(--inner-highlight)',
                  }}
                >
                  <svg
                    width="17"
                    height="17"
                    viewBox="0 0 24 24"
                    fill="none"
                    aria-hidden="true"
                  >
                    <rect x="3" y="12" width="4" height="9" rx="1.2" fill="currentColor" opacity="0.45" />
                    <rect x="10" y="7" width="4" height="14" rx="1.2" fill="currentColor" opacity="0.72" />
                    <rect x="17" y="3" width="4" height="18" rx="1.2" fill="currentColor" />
                  </svg>
                </div>
                <div>
                  <div className="sw-display text-[15px] font-bold tracking-[-0.02em] leading-none">
                    StockWise
                  </div>
                  <div
                    className="text-[11px] font-medium mt-1 leading-none"
                    style={{ color: 'var(--text-secondary)' }}
                  >
                    Inventory Intelligence
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                className="lg:hidden p-1.5 rounded-lg cursor-pointer"
                style={{ color: 'var(--text-secondary)' }}
                aria-label="Close navigation menu"
              >
                <X size={18} />
              </button>
            </div>

            {/* Analytics Modules */}
            <div className="space-y-4">
              <div>
                <div
                  className="text-[10px] font-semibold uppercase tracking-[0.08em] px-2.5 mb-1.5"
                  style={{ color: 'var(--text-muted)' }}
                >
                  Analytics
                </div>
                <nav className="space-y-0.5" aria-label="Primary modules">
                  {analyticsNav.map((item) => {
                    const Icon = item.icon;
                    const active = activeModule === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => {
                          setActiveModule(item.id);
                          setMobileMenuOpen(false);
                        }}
                        className="sw-nav-item w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-[12.5px] font-medium cursor-pointer text-left"
                        style={{
                          backgroundColor: active ? 'var(--accent-soft)' : 'transparent',
                          color: active ? 'var(--accent-platinum-strong)' : 'var(--text-secondary)',
                        }}
                      >
                        <span className="flex items-center gap-2.5">
                          <Icon size={15} strokeWidth={active ? 2.1 : 1.75} />
                          <span>{item.label}</span>
                        </span>
                        {active && (
                          <span
                            className="w-1.5 h-1.5 rounded-full"
                            style={{ backgroundColor: 'var(--accent-platinum-strong)' }}
                            aria-hidden="true"
                          />
                        )}
                      </button>
                    );
                  })}
                </nav>
              </div>

              <div>
                <div
                  className="text-[10px] font-semibold uppercase tracking-[0.08em] px-2.5 mb-1.5"
                  style={{ color: 'var(--text-muted)' }}
                >
                  Workspace Data
                </div>
                <nav className="space-y-0.5" aria-label="Data ingestion">
                  {dataNav.map((item) => {
                    const Icon = item.icon;
                    const active = activeModule === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => {
                          setActiveModule(item.id);
                          setMobileMenuOpen(false);
                        }}
                        className="sw-nav-item w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-[12.5px] font-medium cursor-pointer text-left"
                        style={{
                          backgroundColor: active ? 'var(--accent-soft)' : 'transparent',
                          color: active ? 'var(--accent-platinum-strong)' : 'var(--text-secondary)',
                        }}
                      >
                        <span className="flex items-center gap-2.5">
                          <Icon size={15} strokeWidth={active ? 2.1 : 1.75} />
                          <span>{item.label}</span>
                        </span>
                        {active && (
                          <span
                            className="w-1.5 h-1.5 rounded-full"
                            style={{ backgroundColor: 'var(--accent-platinum-strong)' }}
                            aria-hidden="true"
                          />
                        )}
                      </button>
                    );
                  })}
                </nav>
              </div>
            </div>

            {/* Export Reports */}
            <div className="pt-4 border-t space-y-1.5" style={{ borderColor: 'var(--border-subtle)' }}>
              <div
                className="text-[10px] font-semibold uppercase tracking-[0.08em] px-2.5 mb-1"
                style={{ color: 'var(--text-muted)' }}
              >
                Exports ({filters.dataset === 'imported' ? 'Imported' : 'Demo'})
              </div>
              <a
                href={getCsvExportUrl(csvDataset, filters)}
                download
                className="sw-btn w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-xs font-medium"
                style={{
                  backgroundColor: 'var(--bg-elevated)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-primary)',
                  textDecoration: 'none',
                }}
              >
                <Download size={14} style={{ color: 'var(--accent-platinum)' }} />
                Download Scoped CSV
              </a>
              <a
                href={getExcelExportUrl(filters)}
                download
                className="sw-btn w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-xs font-medium"
                style={{
                  backgroundColor: 'var(--bg-elevated)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-primary)',
                  textDecoration: 'none',
                }}
              >
                <FileSpreadsheet size={14} style={{ color: 'var(--status-success)' }} />
                Excel MIS Workbook
              </a>
              <a
                href={getPdfExportUrl()}
                download
                className="sw-btn w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-xs font-medium"
                style={{
                  backgroundColor: 'var(--bg-elevated)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-primary)',
                  textDecoration: 'none',
                }}
              >
                <FileText size={14} style={{ color: 'var(--status-info)' }} />
                Executive Summary (PDF)
              </a>
            </div>
          </div>

          <div className="border-t" style={{ borderColor: 'var(--border-subtle)' }}>
            {/* Active Dataset Status */}
            <div
              className="px-4 py-3 text-[11px] space-y-1 border-b"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
            >
              <div className="flex items-center gap-2">
                <span
                  className="w-2 h-2 rounded-full shrink-0"
                  style={{
                    backgroundColor:
                      filters.dataset === 'imported' ? 'var(--status-info)' : 'var(--status-success)',
                  }}
                />
                <strong style={{ color: 'var(--text-primary)' }}>
                  {filters.dataset === 'imported' ? 'User Imported Dataset' : 'Synthetic Demo (Seed 42)'}
                </strong>
              </div>
              {meta && (
                <div className="tabular-nums pl-4" style={{ color: 'var(--text-muted)' }}>
                  {meta.dataset_scale.snapshot_rows?.toLocaleString()} snapshots ·{' '}
                  {meta.dataset_scale.sales_rows?.toLocaleString()} sales
                </div>
              )}
            </div>

            {/* Signed-In User & Sign Out */}
            <div className="px-4 py-3 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5 min-w-0">
                <div
                  className="w-8 h-8 rounded-full flex items-center justify-center text-[11px] font-bold shrink-0"
                  style={{
                    backgroundColor: 'var(--accent-soft)',
                    border: '1px solid var(--border-hover)',
                    color: 'var(--accent-platinum-strong)',
                  }}
                >
                  {authUser.initials}
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-semibold truncate" style={{ color: 'var(--text-primary)' }}>
                    {authUser.name}
                  </div>
                  <div className="text-[10.5px] truncate" style={{ color: 'var(--text-muted)' }}>
                    {authUser.role}
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={handleLogout}
                title="Sign out"
                aria-label="Sign out"
                className="sw-btn p-2 rounded-lg cursor-pointer shrink-0"
                style={{
                  backgroundColor: 'var(--bg-elevated)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-secondary)',
                }}
              >
                <LogOut size={14} />
              </button>
            </div>
          </div>
        </aside>

        {/* Main Content */}
        <div className="flex-1 flex flex-col min-w-0">
          {/* Top Frosted Header */}
          <header
            className="sw-glass-header sticky top-0 z-30 border-b"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            {/* Primary Top Row */}
            <div className="px-4 sm:px-6 h-14 flex items-center justify-between gap-3">
              <div className="flex items-center gap-3 min-w-0 flex-1">
                <button
                  type="button"
                  onClick={() => setMobileMenuOpen(true)}
                  className="lg:hidden sw-btn p-2 rounded-lg cursor-pointer shrink-0"
                  style={{
                    backgroundColor: 'var(--bg-elevated)',
                    border: '1px solid var(--border-subtle)',
                    color: 'var(--text-primary)',
                  }}
                  aria-label="Open menu"
                >
                  <Menu size={16} />
                </button>
                <div className="min-w-0 flex items-center gap-2">
                  <h1 className="sw-display text-[15px] font-semibold tracking-[-0.015em] truncate">
                    {activeNavMeta.label}
                  </h1>
                  <span
                    className="hidden md:inline-block text-[11px] px-2 py-0.5 rounded-full font-medium tabular-nums shrink-0"
                    style={{
                      backgroundColor: 'var(--bg-elevated)',
                      color: 'var(--text-secondary)',
                      border: '1px solid var(--border-subtle)',
                    }}
                  >
                    As of {filters.asOfDate} · {filters.lookbackDays}d window
                  </span>
                </div>
              </div>

              {/* Desktop Actions */}
              <div className="hidden lg:flex items-center gap-2 shrink-0">
                <div
                  className="inline-flex rounded-lg p-0.5 text-xs"
                  style={{
                    backgroundColor: 'var(--bg-elevated)',
                    border: '1px solid var(--border-subtle)',
                  }}
                  role="group"
                  aria-label="Dataset source switcher"
                >
                  <button
                    type="button"
                    onClick={() => switchDataset('demo')}
                    className="px-2.5 py-1 rounded-md text-[11.5px] font-medium cursor-pointer transition-colors"
                    style={{
                      backgroundColor: filters.dataset === 'demo' ? 'var(--accent-soft)' : 'transparent',
                      color:
                        filters.dataset === 'demo'
                          ? 'var(--accent-platinum-strong)'
                          : 'var(--text-secondary)',
                    }}
                  >
                    Demo Dataset
                  </button>
                  <button
                    type="button"
                    onClick={() => switchDataset('imported')}
                    className="px-2.5 py-1 rounded-md text-[11.5px] font-medium flex items-center gap-1 cursor-pointer transition-colors"
                    style={{
                      backgroundColor:
                        filters.dataset === 'imported' ? 'var(--accent-soft)' : 'transparent',
                      color:
                        filters.dataset === 'imported'
                          ? 'var(--status-info)'
                          : 'var(--text-secondary)',
                    }}
                  >
                    <Database size={12} />
                    <span>{datasetStatus?.imported.available ? 'Imported Data' : 'Imported (Empty)'}</span>
                  </button>
                </div>

                <button
                  type="button"
                  onClick={() => setActiveModule('import')}
                  className="sw-btn px-3 py-1.5 rounded-lg text-[11.5px] font-semibold flex items-center gap-1.5 cursor-pointer"
                  style={{
                    backgroundColor:
                      activeModule === 'import' ? 'var(--accent-soft)' : 'var(--bg-elevated)',
                    border: '1px solid var(--border-hover)',
                    color: 'var(--accent-platinum-strong)',
                  }}
                >
                  <Upload size={13} /> Import Data
                </button>

                {hasCustomFilters && (
                  <button
                    type="button"
                    onClick={resetAllFilters}
                    className="sw-btn px-2.5 py-1.5 rounded-lg text-[11.5px] font-medium flex items-center gap-1 cursor-pointer"
                    style={{
                      backgroundColor: 'var(--bg-elevated)',
                      border: '1px solid var(--border-subtle)',
                      color: 'var(--text-primary)',
                    }}
                  >
                    <RotateCcw size={13} /> Reset
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
                  className="sw-btn px-2.5 py-1.5 rounded-lg text-[11.5px] font-medium flex items-center gap-1.5 cursor-pointer"
                  style={{
                    backgroundColor: 'var(--bg-elevated)',
                    border: '1px solid var(--border-subtle)',
                    color: 'var(--text-primary)',
                  }}
                  aria-label="Toggle dark and light theme"
                >
                  {theme === 'dark' ? (
                    <>
                      <Sun size={13} style={{ color: 'var(--accent-platinum)' }} />
                      <span>Light Theme</span>
                    </>
                  ) : (
                    <>
                      <Moon size={13} style={{ color: 'var(--accent-platinum)' }} />
                      <span>Dark Theme</span>
                    </>
                  )}
                </button>
              </div>

              {/* Mobile Compact Header Actions (full title room!) */}
              <div className="flex lg:hidden items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  onClick={() => setActiveModule('import')}
                  aria-label="Import Data"
                  title="Import Data"
                  className="sw-btn p-2 rounded-lg cursor-pointer"
                  style={{
                    backgroundColor:
                      activeModule === 'import' ? 'var(--accent-soft)' : 'var(--bg-elevated)',
                    border: '1px solid var(--border-hover)',
                    color: 'var(--accent-platinum-strong)',
                  }}
                >
                  <Upload size={15} />
                </button>
                <button
                  type="button"
                  onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
                  aria-label="Toggle dark and light theme"
                  title="Toggle dark and light theme"
                  className="sw-btn p-2 rounded-lg cursor-pointer"
                  style={{
                    backgroundColor: 'var(--bg-elevated)',
                    border: '1px solid var(--border-subtle)',
                    color: 'var(--text-primary)',
                  }}
                >
                  {theme === 'dark' ? (
                    <Sun size={15} style={{ color: 'var(--accent-platinum)' }} />
                  ) : (
                    <Moon size={15} style={{ color: 'var(--accent-platinum)' }} />
                  )}
                </button>
              </div>
            </div>

            {/* Mobile Secondary Utility Row: Dataset Switcher + Collapsible Filters Toggle */}
            <div
              className="lg:hidden px-4 py-2 border-t flex items-center justify-between gap-2"
              style={{ borderColor: 'var(--border-subtle)' }}
            >
              <div
                className="inline-flex rounded-lg p-0.5 text-[11px]"
                style={{
                  backgroundColor: 'var(--bg-elevated)',
                  border: '1px solid var(--border-subtle)',
                }}
                role="group"
                aria-label="Mobile dataset switcher"
              >
                <button
                  type="button"
                  onClick={() => switchDataset('demo')}
                  className="px-2.5 py-1 rounded-md font-medium cursor-pointer"
                  style={{
                    backgroundColor: filters.dataset === 'demo' ? 'var(--accent-soft)' : 'transparent',
                    color:
                      filters.dataset === 'demo'
                        ? 'var(--accent-platinum-strong)'
                        : 'var(--text-secondary)',
                  }}
                >
                  Demo
                </button>
                <button
                  type="button"
                  onClick={() => switchDataset('imported')}
                  className="px-2.5 py-1 rounded-md font-medium flex items-center gap-1 cursor-pointer"
                  style={{
                    backgroundColor:
                      filters.dataset === 'imported' ? 'var(--accent-soft)' : 'transparent',
                    color:
                      filters.dataset === 'imported'
                        ? 'var(--status-info)'
                        : 'var(--text-secondary)',
                  }}
                >
                  <Database size={11} />
                  <span>{datasetStatus?.imported.available ? 'Imported' : 'Imported (0)'}</span>
                </button>
              </div>

              {activeModule !== 'import' && (
                <button
                  type="button"
                  onClick={() => setMobileFiltersOpen((v) => !v)}
                  className="sw-btn px-2.5 py-1 rounded-lg text-[11px] font-medium flex items-center gap-1.5 cursor-pointer"
                  style={{
                    backgroundColor: mobileFiltersOpen ? 'var(--accent-soft)' : 'var(--bg-elevated)',
                    border: '1px solid var(--border-subtle)',
                    color: 'var(--text-primary)',
                  }}
                  aria-expanded={mobileFiltersOpen}
                >
                  <SlidersHorizontal size={12} style={{ color: 'var(--accent-platinum)' }} />
                  <span>Filters</span>
                  {activeFilterBadgeCount > 0 && (
                    <span
                      className="px-1.5 py-0.2 rounded-full text-[10px] font-semibold tabular-nums"
                      style={{
                        backgroundColor: 'var(--accent-soft)',
                        color: 'var(--accent-platinum-strong)',
                      }}
                    >
                      {activeFilterBadgeCount}
                    </span>
                  )}
                  <ChevronDown
                    size={12}
                    className={`transition-transform ${mobileFiltersOpen ? 'rotate-180' : ''}`}
                  />
                </button>
              )}
            </div>
          </header>

          {/* Global Interactive Filter Bar */}
          {activeModule !== 'import' && (
            <section
              className="px-4 sm:px-6 py-2.5 border-b space-y-2.5"
              style={{
                backgroundColor: 'var(--bg-main)',
                borderColor: 'var(--border-subtle)',
              }}
            >
              <div className={`${mobileFiltersOpen ? 'block' : 'hidden lg:block'} space-y-2.5`}>
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:flex lg:flex-wrap items-center gap-2.5 lg:gap-x-3 lg:gap-y-2 text-[11.5px]">
                  <label className="flex flex-col lg:flex-row lg:items-center gap-1 lg:gap-1.5">
                    <span style={{ color: 'var(--text-muted)' }}>Trend From</span>
                    <input
                      type="date"
                      min={meta?.min_date || '2025-01-01'}
                      max={filters.asOfDate}
                      value={filters.startDate}
                      onChange={(e) =>
                        setFilters((p) => ({ ...p, startDate: e.target.value || p.startDate }))
                      }
                      className="h-8 lg:h-7 px-2 rounded-md text-[11.5px] tabular-nums w-full lg:w-auto"
                      style={{
                        backgroundColor: 'var(--bg-surface)',
                        border: '1px solid var(--border-subtle)',
                        color: 'var(--text-primary)',
                      }}
                    />
                  </label>

                  <label className="flex flex-col lg:flex-row lg:items-center gap-1 lg:gap-1.5">
                    <span style={{ color: 'var(--text-muted)' }}>As-Of</span>
                    <select
                      value={filters.asOfDate}
                      onChange={(e) => {
                        setInvPage(1);
                        setRepPage(1);
                        setFilters((p) => ({ ...p, asOfDate: e.target.value }));
                      }}
                      className="h-8 lg:h-7 px-2 rounded-md text-[11.5px] tabular-nums w-full lg:w-auto"
                      style={{
                        backgroundColor: 'var(--bg-surface)',
                        border: '1px solid var(--border-subtle)',
                        color: 'var(--text-primary)',
                      }}
                    >
                      {(meta?.as_of_dates?.length ? meta.as_of_dates : [filters.asOfDate]).map((d) => (
                        <option key={d} value={d}>
                          {d}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="flex flex-col lg:flex-row lg:items-center gap-1 lg:gap-1.5">
                    <span style={{ color: 'var(--text-muted)' }}>Lookback</span>
                    <select
                      value={filters.lookbackDays}
                      onChange={(e) => {
                        setInvPage(1);
                        setRepPage(1);
                        setFilters((p) => ({ ...p, lookbackDays: Number(e.target.value) }));
                      }}
                      className="h-8 lg:h-7 px-2 rounded-md text-[11.5px] w-full lg:w-auto"
                      style={{
                        backgroundColor: 'var(--bg-surface)',
                        border: '1px solid var(--border-subtle)',
                        color: 'var(--text-primary)',
                      }}
                    >
                      {[30, 60, 90, 120, 180].map((d) => (
                        <option key={d} value={d}>
                          {d} Days
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="flex flex-col lg:flex-row lg:items-center gap-1 lg:gap-1.5">
                    <span style={{ color: 'var(--text-muted)' }}>SKU</span>
                    <select
                      value={filters.skus[0] || ''}
                      onChange={(e) => {
                        setInvPage(1);
                        setRepPage(1);
                        const v = e.target.value;
                        setFilters((p) => ({ ...p, skus: v ? [v] : [] }));
                      }}
                      className="h-8 lg:h-7 px-2 rounded-md text-[11.5px] w-full lg:max-w-[136px]"
                      style={{
                        backgroundColor: 'var(--bg-surface)',
                        border: '1px solid var(--border-subtle)',
                        color: 'var(--text-primary)',
                      }}
                    >
                      <option value="">All SKUs ({meta?.skus?.length || 0})</option>
                      {(meta?.skus || []).map((s) => (
                        <option key={s.sku} value={s.sku}>
                          {s.sku}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="col-span-2 sm:col-span-1 flex flex-col lg:flex-row lg:items-center gap-1 lg:gap-1.5">
                    <span style={{ color: 'var(--text-muted)' }}>Supplier</span>
                    <select
                      value={filters.suppliers[0] || ''}
                      onChange={(e) => {
                        setInvPage(1);
                        setRepPage(1);
                        const v = e.target.value;
                        setFilters((p) => ({ ...p, suppliers: v ? [v] : [] }));
                      }}
                      className="h-8 lg:h-7 px-2 rounded-md text-[11.5px] w-full lg:max-w-[155px]"
                      style={{
                        backgroundColor: 'var(--bg-surface)',
                        border: '1px solid var(--border-subtle)',
                        color: 'var(--text-primary)',
                      }}
                    >
                      <option value="">All Suppliers ({meta?.suppliers?.length || 0})</option>
                      {(meta?.suppliers || []).map((s) => (
                        <option key={s.supplier_code} value={s.supplier_code}>
                          {s.supplier_code} · {s.supplier_name}
                        </option>
                      ))}
                    </select>
                  </label>

                  <div className="col-span-2 sm:col-span-3 lg:w-auto flex flex-wrap items-center gap-1.5">
                    <span className="mr-0.5" style={{ color: 'var(--text-muted)' }}>
                      Warehouses
                    </span>
                    {(meta?.warehouses || []).map((w) => {
                      const active = filters.warehouses.includes(w.warehouse_code);
                      return (
                        <button
                          key={w.warehouse_code}
                          type="button"
                          onClick={() => toggleWarehouse(w.warehouse_code)}
                          className="h-7 lg:h-6 px-2.5 lg:px-2 rounded-md text-[11px] font-medium cursor-pointer transition-colors"
                          style={{
                            backgroundColor: active ? 'var(--accent-soft)' : 'var(--bg-surface)',
                            border: `1px solid ${active ? 'var(--border-hover)' : 'var(--border-subtle)'}`,
                            color: active ? 'var(--accent-platinum-strong)' : 'var(--text-secondary)',
                          }}
                        >
                          {w.warehouse_code}
                        </button>
                      );
                    })}
                  </div>

                  <div className="col-span-2 sm:col-span-3 lg:w-auto flex flex-wrap items-center gap-1.5">
                    <span className="mr-0.5" style={{ color: 'var(--text-muted)' }}>
                      Categories
                    </span>
                    {(meta?.categories || []).map((cat) => {
                      const active = filters.categories.includes(cat);
                      return (
                        <button
                          key={cat}
                          type="button"
                          onClick={() => toggleCategory(cat)}
                          className="h-7 lg:h-6 px-2.5 lg:px-2 rounded-md text-[11px] font-medium cursor-pointer transition-colors"
                          style={{
                            backgroundColor: active ? 'var(--accent-soft)' : 'var(--bg-surface)',
                            border: `1px solid ${active ? 'var(--border-hover)' : 'var(--border-subtle)'}`,
                            color: active ? 'var(--accent-platinum-strong)' : 'var(--text-secondary)',
                          }}
                        >
                          {cat}
                        </button>
                      );
                    })}
                  </div>

                  {hasCustomFilters && (
                    <div className="col-span-2 lg:hidden">
                      <button
                        type="button"
                        onClick={resetAllFilters}
                        className="sw-btn w-full h-8 rounded-md text-xs font-medium flex items-center justify-center gap-1.5 cursor-pointer"
                        style={{
                          backgroundColor: 'var(--bg-elevated)',
                          border: '1px solid var(--border-subtle)',
                          color: 'var(--text-primary)',
                        }}
                      >
                        <RotateCcw size={13} /> Reset Active Filters
                      </button>
                    </div>
                  )}
                </div>
              </div>

              <SyntheticNoticeBanner
                notice={
                  meta?.synthetic_notice ||
                  '100% deterministic synthetic retail data (seed=42, 365 days: 2025-01-01 to 2025-12-31).'
                }
                asOfDate={filters.asOfDate}
                datasetMode={filters.dataset}
              />
            </section>
          )}

          {/* Active Module Content */}
          <main className="flex-1 p-4 sm:p-6 max-w-[1520px] w-full mx-auto">
            {metaError && <ErrorState message={metaError} onRetry={() => setReloadTick((t) => t + 1)} />}

            <Suspense fallback={<LoadingState label="Loading module..." />}>
              {activeModule === 'executive' && (
                <>
                  {filters.dataset === 'imported' && meta && !meta.availability.inventory && (
                    <div className="mb-4">
                      <UnavailableDatasetNotice
                        title="Inventory Snapshots"
                        reason="Your imported dataset does not include inventory snapshot records yet. Import an Inventory / Stock file to unlock valuation and replenishment KPIs."
                        onOpenImport={() => setActiveModule('import')}
                      />
                    </div>
                  )}
                  <ExecutiveOverview
                    data={execData}
                    loading={loading.executive}
                    error={errors.executive}
                    theme={theme}
                    onRetry={() => setReloadTick((t) => t + 1)}
                    onDrillWarehouse={(wh) => {
                      setFilters((p) => ({ ...p, warehouses: [wh], categories: [] }));
                      setInvPage(1);
                      setActiveModule('inventory');
                    }}
                    onNavigate={setActiveModule}
                  />
                </>
              )}

              {activeModule === 'inventory' && (
                <>
                  {filters.dataset === 'imported' && invData?.availability && !invData.availability.fifo_ageing && (
                    <div className="mb-4">
                      <UnavailableDatasetNotice
                        title="FIFO Ledger Batch Ageing"
                        reason="Stock Movements ledger rows are absent in the active imported dataset. Approximate last-receipt ageing is shown instead of FIFO layers."
                        onOpenImport={() => setActiveModule('import')}
                      />
                    </div>
                  )}
                  <InventoryIntelligence
                    data={invData}
                    loading={loading.inventory}
                    error={errors.inventory}
                    theme={theme}
                    onRetry={() => setReloadTick((t) => t + 1)}
                    selectedWarehouses={filters.warehouses}
                    selectedCategories={filters.categories}
                    abcFilter={invAbcFilter}
                    onAbcFilterChange={(cls) => {
                      setInvAbcFilter(cls);
                      setInvPage(1);
                    }}
                    search={invSearch}
                    onSearchChange={(q) => {
                      setInvSearch(q);
                      setInvPage(1);
                    }}
                    sortBy={invSort.by}
                    sortDir={invSort.dir}
                    onSortChange={(col) =>
                      setInvSort((prev) => ({
                        by: col,
                        dir: prev.by === col && prev.dir === 'desc' ? 'asc' : 'desc',
                      }))
                    }
                    onPageChange={setInvPage}
                    onDrillWarehouse={(wh) => {
                      setFilters((p) => ({ ...p, warehouses: [wh] }));
                      setInvPage(1);
                    }}
                    onDrillCategory={(cat) => {
                      setFilters((p) => ({ ...p, categories: [cat] }));
                      setInvPage(1);
                    }}
                    onResetDrill={(lvl) => {
                      setInvPage(1);
                      setSelectedSku(null);
                      if (lvl === 'company') {
                        setFilters((p) => ({ ...p, warehouses: [], categories: [] }));
                      } else {
                        setFilters((p) => ({ ...p, categories: [] }));
                      }
                    }}
                    skuDetail={skuDetail}
                    onSelectSku={setSelectedSku}
                    onCloseSku={() => setSelectedSku(null)}
                  />
                </>
              )}

              {activeModule === 'replenishment' && (
                <>
                  {filters.dataset === 'imported' && repData?.availability && !repData.availability.sales && (
                    <div className="mb-4">
                      <UnavailableDatasetNotice
                        title="Demand Variability & Statistical Safety Stock"
                        reason="Imported dataset contains no Sales / Demand history yet. Reorder demand averages and statistical Z=1.65 safety stocks require sales transactions."
                        onOpenImport={() => setActiveModule('import')}
                      />
                    </div>
                  )}
                  <ReplenishmentIntelligence
                    data={repData}
                    loading={loading.replenishment}
                    error={errors.replenishment}
                    theme={theme}
                    onRetry={() => setReloadTick((t) => t + 1)}
                    actionFilter={repActions}
                    onActionFilterChange={(acts) => {
                      setRepActions(acts);
                      setRepPage(1);
                    }}
                    search={repSearch}
                    onSearchChange={(q) => {
                      setRepSearch(q);
                      setRepPage(1);
                    }}
                    sortBy={repSort.by}
                    onSortChange={(col) =>
                      setRepSort((prev) => ({
                        by: col,
                        dir: prev.by === col && prev.dir === 'desc' ? 'asc' : 'desc',
                      }))
                    }
                    onPageChange={setRepPage}
                  />
                </>
              )}

              {activeModule === 'suppliers' && (
                <>
                  {filters.dataset === 'imported' && supData?.availability && !supData.availability.suppliers && (
                    <div className="mb-4">
                      <UnavailableDatasetNotice
                        title="Supplier Scorecard"
                        reason="No suppliers exist in the imported dataset yet. Upload a Suppliers master file to evaluate vendor reliability."
                        onOpenImport={() => setActiveModule('import')}
                      />
                    </div>
                  )}
                  <SupplierAnalytics
                    data={supData}
                    loading={loading.suppliers}
                    error={errors.suppliers}
                    theme={theme}
                    onRetry={() => setReloadTick((t) => t + 1)}
                    tierFilter={supTiers}
                    onTierFilterChange={setSupTiers}
                    search={supSearch}
                    onSearchChange={setSupSearch}
                  />
                </>
              )}

              {activeModule === 'insights' && (
                <BusinessInsights
                  data={insData}
                  loading={loading.insights}
                  error={errors.insights}
                  onRetry={() => setReloadTick((t) => t + 1)}
                  onNavigate={setActiveModule}
                />
              )}

              {activeModule === 'import' && (
                <ImportDataView
                  datasetStatus={datasetStatus}
                  onDatasetUpdated={(nextStatus) => {
                    setDatasetStatus(nextStatus);
                    if (!nextStatus.imported.available && filters.dataset === 'imported') {
                      setFilters((p) => ({
                        ...p,
                        dataset: 'demo',
                        warehouses: [],
                        categories: [],
                        skus: [],
                        suppliers: [],
                      }));
                    }
                    setReloadTick((t) => t + 1);
                  }}
                  onSwitchToImported={() => {
                    setFilters((p) => ({
                      ...p,
                      dataset: 'imported',
                      warehouses: [],
                      categories: [],
                      skus: [],
                      suppliers: [],
                    }));
                    setActiveModule('executive');
                  }}
                />
              )}
            </Suspense>
          </main>
        </div>
      </div>
    </>
  );
}

export default App;
