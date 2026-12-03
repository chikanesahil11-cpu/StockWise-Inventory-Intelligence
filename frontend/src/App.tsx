import { useCallback, useEffect, useState } from 'react';
import {
  BarChart3,
  Boxes,
  Download,
  FileSpreadsheet,
  FileText,
  Lightbulb,
  Menu,
  Moon,
  RefreshCw,
  RotateCcw,
  Sun,
  Truck,
  X,
} from 'lucide-react';
import {
  getBusinessInsights,
  getCsvExportUrl,
  getExcelExportUrl,
  getExecutiveOverview,
  getFilterMetadata,
  getInventoryIntelligence,
  getPdfExportUrl,
  getReplenishment,
  getSkuDetail,
  getSuppliers,
} from './api';
import { ErrorState, SyntheticNoticeBanner } from './components/UiPrimitives';
import { BusinessInsights } from './modules/BusinessInsights';
import { ExecutiveOverview } from './modules/ExecutiveOverview';
import { InventoryIntelligence } from './modules/InventoryIntelligence';
import { ReplenishmentIntelligence } from './modules/ReplenishmentIntelligence';
import { SupplierAnalytics } from './modules/SupplierAnalytics';
import type {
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

const NAV_ITEMS: { id: ModuleId; label: string; shortLabel: string; icon: typeof BarChart3 }[] = [
  { id: 'executive', label: 'Executive Overview', shortLabel: 'Overview', icon: BarChart3 },
  { id: 'inventory', label: 'Inventory Intelligence', shortLabel: 'Inventory', icon: Boxes },
  { id: 'replenishment', label: 'Replenishment Intelligence', shortLabel: 'Replenish', icon: RefreshCw },
  { id: 'suppliers', label: 'Supplier & Procurement', shortLabel: 'Suppliers', icon: Truck },
  { id: 'insights', label: 'Business Insights', shortLabel: 'Insights', icon: Lightbulb },
];

export function App() {
  const [theme, setTheme] = useState<ThemeMode>('dark');
  const [activeModule, setActiveModule] = useState<ModuleId>('executive');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [meta, setMeta] = useState<FilterMetadata | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);

  const [filters, setFilters] = useState<GlobalFilters>({
    startDate: '2025-01-01',
    asOfDate: '2025-12-31',
    lookbackDays: 90,
    warehouses: [],
    categories: [],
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
  });
  const [errors, setErrors] = useState<Record<ModuleId, string | null>>({
    executive: null,
    inventory: null,
    replenishment: null,
    suppliers: null,
    insights: null,
  });
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  useEffect(() => {
    const ctrl = new AbortController();
    getFilterMetadata(ctrl.signal)
      .then((m) => {
        setMeta(m);
        setFilters((prev) => ({
          ...prev,
          startDate: m.min_date || prev.startDate,
          asOfDate: m.max_date || prev.asOfDate,
        }));
      })
      .catch((err) => {
        if (!ctrl.signal.aborted) setMetaError(err.message || 'Failed to load metadata');
      });
    return () => ctrl.abort();
  }, []);

  const loadActiveModule = useCallback(
    (mod: ModuleId, signal: AbortSignal) => {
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
        req = getSuppliers(
          filters,
          { tiers: supTiers, search: supSearch },
          signal,
        ).then(setSupData);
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
    [filters, invAbcFilter, invSearch, invSort, invPage, repActions, repSearch, repSort, repPage, supTiers, supSearch],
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
    setFilters({
      startDate: meta?.min_date || '2025-01-01',
      asOfDate: meta?.max_date || '2025-12-31',
      lookbackDays: 90,
      warehouses: [],
      categories: [],
    });
  };

  const hasCustomFilters =
    filters.warehouses.length > 0 ||
    filters.categories.length > 0 ||
    filters.lookbackDays !== 90 ||
    (meta?.max_date ? filters.asOfDate !== meta.max_date : false) ||
    (meta?.min_date ? filters.startDate !== meta.min_date : false);

  const csvDataset =
    activeModule === 'replenishment'
      ? 'replenishment'
      : activeModule === 'suppliers'
        ? 'suppliers'
        : 'inventory';

  return (
    <div className="min-h-screen flex flex-col lg:flex-row">
      {/* Sidebar Navigation (Desktop) */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 transform transition-transform duration-200 lg:static lg:translate-x-0 flex flex-col justify-between border-r ${
          mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
        }}
      >
        <div className="p-4 space-y-6">
          <div className="flex items-center justify-between">
            <div>
              <div
                className="text-[10px] font-bold uppercase tracking-[0.18em]"
                style={{ color: 'var(--accent-gold)' }}
              >
                Decision Intelligence
              </div>
              <div className="text-lg font-bold tracking-tight mt-0.5">StockWise</div>
              <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                Inventory &amp; Supply Chain BI
              </div>
            </div>
            <button
              onClick={() => setMobileMenuOpen(false)}
              className="lg:hidden p-1.5 rounded cursor-pointer"
              style={{ color: 'var(--text-secondary)' }}
              aria-label="Close navigation menu"
            >
              <X size={18} />
            </button>
          </div>

          <nav className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = activeModule === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => {
                    setActiveModule(item.id);
                    setMobileMenuOpen(false);
                  }}
                  className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-medium transition-colors cursor-pointer text-left"
                  style={{
                    backgroundColor: active ? 'var(--accent-gold-soft)' : 'transparent',
                    color: active ? 'var(--accent-gold)' : 'var(--text-secondary)',
                    borderLeft: active ? '2px solid var(--accent-gold)' : '2px solid transparent',
                  }}
                >
                  <Icon size={16} />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>

          {/* Reporting Deliverables Export Panel */}
          <div className="pt-4 border-t space-y-2" style={{ borderColor: 'var(--border-subtle)' }}>
            <div
              className="text-[10px] font-semibold uppercase tracking-wider px-1"
              style={{ color: 'var(--text-secondary)' }}
            >
              Export Reports
            </div>
            <a
              href={getCsvExportUrl(csvDataset, filters)}
              download
              className="w-full flex items-center gap-2 px-3 py-2 rounded text-xs font-medium transition-colors"
              style={{
                backgroundColor: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--text-primary)',
                textDecoration: 'none',
              }}
            >
              <Download size={14} style={{ color: 'var(--accent-gold)' }} />
              Download Scoped CSV
            </a>
            <a
              href={getExcelExportUrl(filters)}
              download
              className="w-full flex items-center gap-2 px-3 py-2 rounded text-xs font-medium transition-colors"
              style={{
                backgroundColor: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--text-primary)',
                textDecoration: 'none',
              }}
            >
              <FileSpreadsheet size={14} style={{ color: 'var(--status-success)' }} />
              Excel MIS Workbook (.xlsx)
            </a>
            <a
              href={getPdfExportUrl()}
              download
              className="w-full flex items-center gap-2 px-3 py-2 rounded text-xs font-medium transition-colors"
              style={{
                backgroundColor: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--text-primary)',
                textDecoration: 'none',
              }}
            >
              <FileText size={14} style={{ color: 'var(--accent-blue)' }} />
              Executive Summary (PDF)
            </a>
          </div>
        </div>

        <div
          className="p-4 border-t text-[11px] space-y-1"
          style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
        >
          <div>Dataset: 365 days · Seed 42</div>
          {meta && (
            <div className="tabular-nums">
              {meta.dataset_scale.snapshot_rows?.toLocaleString()} snapshots ·{' '}
              {meta.dataset_scale.sales_rows?.toLocaleString()} sales
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Bar */}
        <header
          className="sticky top-0 z-30 border-b px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
          }}
        >
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileMenuOpen(true)}
              className="lg:hidden p-2 rounded cursor-pointer"
              style={{
                backgroundColor: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--text-primary)',
              }}
              aria-label="Open menu"
            >
              <Menu size={16} />
            </button>
            <div>
              <h1 className="text-sm sm:text-base font-semibold tracking-tight">
                StockWise — Inventory &amp; Supply Chain Intelligence
              </h1>
              <p className="text-[11px] hidden sm:block" style={{ color: 'var(--text-secondary)' }}>
                Transform inventory data into actionable business decisions.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {hasCustomFilters && (
              <button
                onClick={resetAllFilters}
                className="px-2.5 py-1.5 rounded text-xs font-medium flex items-center gap-1 cursor-pointer"
                style={{
                  backgroundColor: 'var(--bg-elevated)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-primary)',
                }}
              >
                <RotateCcw size={13} /> Reset Filters
              </button>
            )}
            <button
              onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
              className="px-3 py-1.5 rounded text-xs font-medium flex items-center gap-1.5 cursor-pointer"
              style={{
                backgroundColor: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--text-primary)',
              }}
              aria-label="Toggle dark and light theme"
            >
              {theme === 'dark' ? (
                <>
                  <Sun size={14} style={{ color: 'var(--accent-gold)' }} /> Light Mode
                </>
              ) : (
                <>
                  <Moon size={14} style={{ color: 'var(--accent-gold)' }} /> Obsidian Mode
                </>
              )}
            </button>
          </div>
        </header>

        {/* Global Interactive Filter Bar */}
        <section
          className="px-4 sm:px-6 py-3 border-b space-y-2.5"
          style={{
            backgroundColor: 'var(--bg-main)',
            borderColor: 'var(--border-subtle)',
          }}
        >
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <label className="flex items-center gap-1.5">
              <span style={{ color: 'var(--text-secondary)' }}>Trend From:</span>
              <input
                type="date"
                min={meta?.min_date || '2025-01-01'}
                max={filters.asOfDate}
                value={filters.startDate}
                onChange={(e) =>
                  setFilters((p) => ({ ...p, startDate: e.target.value || p.startDate }))
                }
                className="px-2 py-1 rounded text-xs"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-primary)',
                }}
              />
            </label>

            <label className="flex items-center gap-1.5">
              <span style={{ color: 'var(--text-secondary)' }}>As-Of Date:</span>
              <select
                value={filters.asOfDate}
                onChange={(e) => {
                  setInvPage(1);
                  setRepPage(1);
                  setFilters((p) => ({ ...p, asOfDate: e.target.value }));
                }}
                className="px-2 py-1 rounded text-xs"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-primary)',
                }}
              >
                {(meta?.as_of_dates || ['2025-12-31']).map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
            </label>

            <label className="flex items-center gap-1.5">
              <span style={{ color: 'var(--text-secondary)' }}>Lookback:</span>
              <select
                value={filters.lookbackDays}
                onChange={(e) => {
                  setInvPage(1);
                  setRepPage(1);
                  setFilters((p) => ({ ...p, lookbackDays: Number(e.target.value) }));
                }}
                className="px-2 py-1 rounded text-xs"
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

            <div className="flex flex-wrap items-center gap-1.5">
              <span style={{ color: 'var(--text-secondary)' }}>Warehouses:</span>
              {(meta?.warehouses || []).map((w) => {
                const active = filters.warehouses.includes(w.warehouse_code);
                return (
                  <button
                    key={w.warehouse_code}
                    onClick={() => toggleWarehouse(w.warehouse_code)}
                    className="px-2 py-0.5 rounded text-[11px] font-medium cursor-pointer"
                    style={{
                      backgroundColor: active ? 'var(--accent-gold-soft)' : 'var(--bg-surface)',
                      border: `1px solid ${active ? 'var(--accent-gold)' : 'var(--border-subtle)'}`,
                      color: active ? 'var(--accent-gold)' : 'var(--text-secondary)',
                    }}
                  >
                    {w.warehouse_code}
                  </button>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span style={{ color: 'var(--text-secondary)' }}>Categories:</span>
              {(meta?.categories || []).map((cat) => {
                const active = filters.categories.includes(cat);
                return (
                  <button
                    key={cat}
                    onClick={() => toggleCategory(cat)}
                    className="px-2 py-0.5 rounded text-[11px] font-medium cursor-pointer"
                    style={{
                      backgroundColor: active ? 'var(--accent-gold-soft)' : 'var(--bg-surface)',
                      border: `1px solid ${active ? 'var(--accent-gold)' : 'var(--border-subtle)'}`,
                      color: active ? 'var(--accent-gold)' : 'var(--text-secondary)',
                    }}
                  >
                    {cat}
                  </button>
                );
              })}
            </div>
          </div>

          <SyntheticNoticeBanner
            notice={
              meta?.synthetic_notice ||
              '100% deterministic synthetic retail data (seed=42, 365 days: 2025-01-01 to 2025-12-31).'
            }
            asOfDate={filters.asOfDate}
          />
        </section>

        {/* Active Module Content */}
        <main className="flex-1 p-4 sm:p-6 max-w-[1520px] w-full mx-auto">
          {metaError && <ErrorState message={metaError} onRetry={() => window.location.reload()} />}

          {activeModule === 'executive' && (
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
          )}

          {activeModule === 'inventory' && (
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
          )}

          {activeModule === 'replenishment' && (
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
          )}

          {activeModule === 'suppliers' && (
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
        </main>
      </div>
    </div>
  );
}

export default App;
