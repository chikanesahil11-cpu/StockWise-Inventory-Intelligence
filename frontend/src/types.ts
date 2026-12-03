export type ModuleId =
  | 'executive'
  | 'inventory'
  | 'replenishment'
  | 'suppliers'
  | 'insights'
  | 'import';

export type ThemeMode = 'dark' | 'light';
export type DatasetSource = 'demo' | 'imported';

export interface AuthUser {
  name: string;
  email: string;
  role: string;
  initials: string;
}

export interface LoginResponse {
  authenticated: boolean;
  user: AuthUser;
}

export interface GlobalFilters {
  dataset: DatasetSource;
  startDate: string;
  asOfDate: string;
  lookbackDays: number;
  warehouses: string[];
  categories: string[];
  skus: string[];
  suppliers: string[];
}

export interface DatasetAvailability {
  inventory: boolean;
  sales: boolean;
  purchase_orders: boolean;
  stock_movements: boolean;
  suppliers: boolean;
  fifo_ageing?: boolean;
}

export interface ImportHistoryEntry {
  id: string;
  timestamp: string;
  filename: string;
  dataset_type: string;
  sheet_name: string;
  imported_rows: number;
  rejected_rows: number;
  file_hash: string;
  status: string;
}

export interface DatasetStatusResponse {
  demo: { available: boolean; label: string };
  imported: {
    available: boolean;
    label: string;
    counts: Record<string, number>;
    availability: DatasetAvailability;
    min_date: string | null;
    max_date: string | null;
  };
  history: ImportHistoryEntry[];
}

export interface ImportSchemaMeta {
  max_file_size_bytes: number;
  supported_extensions: string[];
  dataset_types: Record<
    string,
    {
      label: string;
      description: string;
      required: string[];
      optional: string[];
      types: Record<string, string>;
    }
  >;
}

export interface StagedUploadResponse {
  stage_id: string;
  filename: string;
  file_hash: string;
  sheet_names: string[];
  active_sheet: string;
  total_rows: number;
  detected_columns: string[];
  suggested_mapping: Record<string, string>;
  required_fields: string[];
  optional_fields: string[];
  preview_rows: Record<string, string>[];
}

export interface ValidateImportResponse {
  validation_id: string;
  stage_id: string;
  filename: string;
  dataset_type: string;
  sheet_name: string;
  total_rows: number;
  valid_rows: number;
  rejected_rows: number;
  duplicates_count: number;
  missing_values_count: number;
  unmapped_columns: string[];
  warnings: string[];
  preview_valid_rows: Record<string, unknown>[];
  errors_preview: {
    row_number: number;
    errors: string[];
    raw: Record<string, string>;
  }[];
}

export interface CommitImportResponse {
  status: string;
  imported_rows: number;
  rejected_rows: number;
  dataset_type: string;
  filename: string;
  validation_id: string;
  dataset_status: DatasetStatusResponse;
}

export interface FilterMetadata {
  dataset_source: DatasetSource;
  as_of_dates: string[];
  min_date: string | null;
  max_date: string | null;
  warehouses: {
    warehouse_code: string;
    warehouse_name: string;
    region: string;
    city: string;
  }[];
  categories: string[];
  skus: { sku: string; product_name: string; category: string }[];
  suppliers: { supplier_code: string; supplier_name: string }[];
  dataset_scale: {
    snapshot_rows: number;
    sales_rows: number;
    po_rows: number;
    product_count: number;
  };
  availability: DatasetAvailability;
  synthetic_notice: string;
}

export interface BusinessInsight {
  id: string;
  title: string;
  category: string;
  severity: 'CRITICAL' | 'WARNING' | 'INFO' | 'POSITIVE';
  badge: string;
  target_module: ModuleId;
  scope: {
    warehouse_code: string;
    category: string;
    sku: string | null;
    supplier_code: string | null;
  };
  observation: string;
  evidence: string;
  business_impact: string;
  recommended_action: string;
}

export interface ExecutiveOverviewResponse {
  dataset_source?: DatasetSource;
  availability?: DatasetAvailability;
  as_of_date: string;
  lookback_days: number;
  kpis: {
    as_of_date: string;
    active_pairs: number;
    inventory_value: number;
    on_hand_units: number;
    reserved_units: number;
    available_units: number;
    open_po_units: number;
    inventory_position_units: number;
    availability_stockout_rate_pct: number;
    physical_stockout_rate_pct: number;
    scoped: boolean;
    cogs: number;
    avg_inventory_value: number;
    period_turnover: number | null;
    annualized_turnover: number | null;
    dio_days: number | null;
    reorder_alerts_count: number;
    expedite_alerts_count: number;
    overdue_po_count: number;
  };
  valuation_trend: {
    date: string;
    inventory_value: number;
    on_hand_units: number;
    available_units: number;
  }[];
  monthly_demand_trend: {
    year_month: string;
    shipped_units: number;
    unfulfilled_units: number;
    shipped_cogs: number;
    shipped_revenue: number;
  }[];
  warehouse_comparison: {
    warehouse_code: string;
    warehouse_name: string;
    on_hand_units: number;
    reserved_units: number;
    available_units: number;
    open_po_units: number;
    inventory_position_units: number;
    inventory_value: number;
    availability_stockout_rate_pct: number;
    physical_stockout_rate_pct: number;
  }[];
  abc_distribution: {
    abc_class: string;
    sku_count: number;
    consumption_value: number;
    closing_inventory_value: number;
  }[];
  stock_health: {
    classification: string;
    pairs: number;
  }[];
  critical_alerts: {
    warehouse_code: string;
    sku: string;
    category: string;
    inventory_position_units: number;
    adv_rop_units: number;
    adv_suggested_order_qty: number;
    adv_estimated_order_cost: number;
    adv_action: string;
    reason: string;
  }[];
  executive_insights: BusinessInsight[];
}

export interface InventorySkuRow {
  warehouse_code: string;
  warehouse_name: string;
  sku: string;
  product_name: string;
  category: string;
  sub_category: string;
  abc_class: string;
  on_hand_units: number;
  reserved_units: number;
  available_units: number;
  open_po_units: number;
  inventory_position_units: number;
  inventory_value: number;
  annualized_turnover: number | null;
  dio_days: number | null;
  demand_classification: string;
  trend_classification: string;
  observed_demand_change_pct: number | null;
  recent_unfulfilled_units: number;
  days_since_last_receipt: number | null;
  ageing_bucket_approx: string;
  potential_dead_stock: boolean;
}

export interface InventoryIntelligenceResponse {
  dataset_source?: DatasetSource;
  availability?: DatasetAvailability;
  as_of_date: string;
  lookback_days: number;
  ageing_limitation_note: string;
  summary: {
    dead_stock_pairs: number;
    dead_stock_value: number;
    slow_moving_pairs: number;
    stockout_constrained_pairs: number;
    zero_demand_pairs: number;
    fifo_reconciled_pairs: number;
    fifo_total_units: number;
  };
  abc_summary: {
    abc_class: string;
    sku_count: number;
    sku_share_pct: number;
    consumption_units: number;
    consumption_value: number;
    consumption_value_share_pct: number;
    closing_inventory_value: number;
    inventory_value_share_pct: number;
  }[];
  abc_pareto: {
    sku: string;
    product_name: string;
    category: string;
    abc_class: string;
    consumption_value: number;
    cumulative_value_pct: number;
  }[];
  ageing_comparison: {
    ageing_bucket: string;
    fifo_units: number;
    approx_last_receipt_units: number;
    unit_diff_fifo_minus_approx: number;
    fifo_value: number;
    approx_last_receipt_value: number;
    value_diff_fifo_minus_approx: number;
  }[];
  fifo_reconciliation: {
    reconciled_pairs: number;
    total_fifo_units: number;
    reconciliation_passed: boolean;
    proxy_source_units: Record<string, number>;
  };
  warehouse_breakdown: {
    warehouse_code: string;
    warehouse_name: string;
    on_hand_units: number;
    available_units: number;
    inventory_value: number;
    availability_stockout_rate_pct: number;
    physical_stockout_rate_pct: number;
  }[];
  category_breakdown: {
    category: string;
    on_hand_units: number;
    available_units: number;
    inventory_value: number;
  }[];
  sku_table: {
    items: InventorySkuRow[];
    total: number;
    page: number;
    page_size: number;
    total_pages: number;
  };
}

export interface ReplenishmentResponse {
  dataset_source?: DatasetSource;
  availability?: DatasetAvailability;
  as_of_date: string;
  lookback_days: number;
  methodology_disclosure: string;
  summary: {
    as_of_date: string;
    evaluated_pairs: number;
    mvp_reorder_count: number;
    adv_reorder_count: number;
    mvp_total_order_units: number;
    adv_total_order_units: number;
    mvp_total_order_cost: number;
    adv_total_order_cost: number;
    mvp_total_safety_stock_units: number;
    adv_total_safety_stock_units: number;
    overdue_open_po_count: number;
    order_cost_diff: number;
  };
  by_warehouse: {
    warehouse_code: string;
    mvp_reorder_count: number;
    adv_reorder_count: number;
    mvp_order_units: number;
    adv_order_units: number;
    mvp_order_cost: number;
    adv_order_cost: number;
  }[];
  stockout_risk_distribution: { action: string; pairs: number }[];
  demand_vs_available: {
    label: string;
    sku: string;
    warehouse_code: string;
    avg_daily_demand: number;
    lead_time_demand: number;
    available_units: number;
    adv_rop_units: number;
    adv_action: string;
  }[];
  overdue_purchase_orders: {
    po_number: string;
    order_date: string;
    expected_delivery_date: string;
    days_overdue: number;
    status: string;
    supplier_code: string;
    supplier_name: string;
    warehouse_code: string;
    ordered_qty: number;
    received_qty: number;
    open_qty: number;
    open_value: number;
  }[];
  recommendations_table: {
    items: {
      warehouse_code: string;
      sku: string;
      product_name: string;
      category: string;
      supplier_code: string | null;
      avg_daily_demand: number;
      demand_std_dev: number;
      effective_lead_time_days: number;
      inventory_position_units: number;
      available_units: number | null;
      mvp_safety_stock_units: number;
      adv_safety_stock_units: number;
      mvp_rop_units: number;
      adv_rop_units: number;
      mvp_suggested_order_qty: number;
      adv_suggested_order_qty: number;
      mvp_estimated_order_cost: number;
      adv_estimated_order_cost: number;
      order_cost_diff: number;
      mvp_action: string;
      adv_action: string;
      reason: string;
    }[];
    total: number;
    page: number;
    page_size: number;
    total_pages: number;
  };
}

export interface SuppliersResponse {
  dataset_source?: DatasetSource;
  availability?: DatasetAvailability;
  as_of_date: string;
  insufficient_history_warning: string;
  summary: {
    total_suppliers: number;
    scored_suppliers: number;
    insufficient_history_suppliers: number;
    avg_otd_rate_pct: number | null;
    avg_fill_rate_pct: number | null;
    avg_delay_days: number | null;
    avg_composite_score: number | null;
    overdue_open_pos: number;
  };
  suppliers: {
    supplier_code: string;
    supplier_name: string;
    country: string;
    promised_lead_time_days: number;
    completed_po_count: number;
    active_open_po_count: number;
    overdue_open_po_count: number;
    otd_rate_pct: number | null;
    fill_rate_pct: number | null;
    avg_delay_days: number | null;
    delay_penalty_score: number | null;
    composite_score: number | null;
    performance_tier: string;
    otd_history_status: string;
    total_po_spend: number;
    ordered_units: number;
  }[];
}

export interface InsightsResponse {
  dataset_source?: DatasetSource;
  availability?: DatasetAvailability;
  as_of_date: string;
  lookback_days: number;
  methodology_label: string;
  insights: BusinessInsight[];
}

export interface SkuDetailResponse {
  sku: string;
  product_name: string;
  category: string;
  sub_category: string;
  as_of_date: string;
  abc: {
    rank: number;
    abc_class: string;
    consumption_units: number;
    consumption_value: number;
    value_share_pct: number;
  } | null;
  turnover: {
    annualized_turnover: number | null;
    dio_days: number | null;
    cogs: number;
  } | null;
  warehouse_positions: {
    warehouse_code: string;
    warehouse_name: string;
    on_hand_units: number;
    reserved_units: number;
    available_units: number;
    open_po_units: number;
    inventory_position_units: number;
    inventory_value: number;
  }[];
  replenishment: {
    warehouse_code: string;
    adv_action: string;
    adv_rop_units: number;
    adv_suggested_order_qty: number;
    adv_estimated_order_cost: number;
  }[];
  ageing_candidates: {
    warehouse_code: string;
    days_since_last_receipt: number | null;
    ageing_bucket_approx: string;
    potential_dead_stock: boolean;
  }[];
  demand_trends: {
    warehouse_code: string;
    demand_classification: string;
    trend_classification: string;
    recent_unfulfilled_units: number;
  }[];
}
