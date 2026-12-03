import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  Download,
  FileSpreadsheet,
  History,
  RotateCcw,
  ShieldAlert,
  Upload,
} from 'lucide-react';
import {
  commitStagedImport,
  getDataDictionaryUrl,
  getImportErrorsUrl,
  getImportSchema,
  getImportTemplateUrl,
  resetImportedDataset,
  stageImportFile,
  validateStagedImport,
} from '../api';
import { SectionHeader, StatusBadge } from '../components/UiPrimitives';
import type {
  CommitImportResponse,
  DatasetStatusResponse,
  ImportSchemaMeta,
  StagedUploadResponse,
  ValidateImportResponse,
} from '../types';

const STEPS = [
  '1. Select File',
  '2. Dataset & Sheet',
  '3. Column Mapping',
  '4. Data Preview',
  '5. Validation',
  '6. Confirm Import',
  '7. Results',
];

export function ImportDataView({
  datasetStatus,
  onDatasetUpdated,
  onSwitchToImported,
}: {
  datasetStatus: DatasetStatusResponse | null;
  onDatasetUpdated: (next: DatasetStatusResponse) => void;
  onSwitchToImported: () => void;
}) {
  const [step, setStep] = useState(1);
  const [schema, setSchema] = useState<ImportSchemaMeta | null>(null);
  const [datasetType, setDatasetType] = useState<string>('inventory');
  const [dragActive, setDragActive] = useState(false);

  const [staged, setStaged] = useState<StagedUploadResponse | null>(null);
  const [sheetName, setSheetName] = useState<string>('');
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [validated, setValidated] = useState<ValidateImportResponse | null>(null);
  const [committed, setCommitted] = useState<CommitImportResponse | null>(null);

  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    getImportSchema(ctrl.signal)
      .then(setSchema)
      .catch(() => {});
    return () => ctrl.abort();
  }, []);

  const currentSchema = schema?.dataset_types?.[datasetType];

  const handleFileSelected = async (file: File | undefined) => {
    if (!file) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const res = await stageImportFile(file, datasetType);
      setStaged(res);
      setSheetName(res.active_sheet);
      setMapping(res.suggested_mapping);
      setValidated(null);
      setCommitted(null);
      setStep(2);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to stage file');
    } finally {
      setBusy(false);
    }
  };

  const handleDatasetTypeChange = (nextType: string) => {
    setDatasetType(nextType);
    setValidated(null);
    if (staged && schema?.dataset_types?.[nextType]) {
      // Re-run clean auto-mapping locally using schema field names
      const tgt = schema.dataset_types[nextType];
      const allFields = [...tgt.required, ...tgt.optional];
      const normSet = new Set(allFields.map((f) => f.toLowerCase()));
      const remapped: Record<string, string> = {};
      staged.detected_columns.forEach((col) => {
        const norm = col.trim().toLowerCase().replace(/\s+/g, '_').replace(/-/g, '_');
        if (normSet.has(norm)) remapped[col] = norm;
      });
      setMapping(remapped);
    }
  };

  const handleValidate = async () => {
    if (!staged) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const res = await validateStagedImport({
        stage_id: staged.stage_id,
        dataset_type: datasetType,
        sheet_name: sheetName || staged.active_sheet,
        mapping,
      });
      setValidated(res);
      setStep(5);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Validation failed');
    } finally {
      setBusy(false);
    }
  };

  const handleCommit = async () => {
    if (!staged || !validated) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const res = await commitStagedImport({
        stage_id: staged.stage_id,
        validation_id: validated.validation_id,
      });
      setCommitted(res);
      onDatasetUpdated(res.dataset_status);
      setStep(7);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Import commit failed');
    } finally {
      setBusy(false);
    }
  };

  const handleResetImported = async () => {
    setErrorMsg(null);
    setBusy(true);
    try {
      const res = await resetImportedDataset();
      onDatasetUpdated(res.status);
      setStaged(null);
      setValidated(null);
      setCommitted(null);
      setStep(1);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to reset imported dataset');
    } finally {
      setBusy(false);
    }
  };

  const mappedTargetValues = new Set(Object.values(mapping).filter((v) => v && v !== '__ignore__'));
  const unmappedCols = (staged?.detected_columns || []).filter(
    (c) => !mapping[c] || mapping[c] === '__ignore__',
  );
  const missingReq = (currentSchema?.required || []).filter((r) => !mappedTargetValues.has(r));

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Import User Dataset (Isolated Staging & Validation)"
        subtitle="Upload your own .csv or .xlsx inventory, sales, purchase orders, suppliers, or stock movements without touching the original demo dataset."
        right={
          <div className="flex items-center gap-2">
            <a
              href={getDataDictionaryUrl('csv')}
              download
              className="sw-btn px-3 py-1.5 rounded text-xs font-medium flex items-center gap-1.5"
              style={{
                backgroundColor: 'var(--bg-surface)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--text-primary)',
                textDecoration: 'none',
              }}
            >
              <Download size={13} /> Data Dictionary (CSV)
            </a>
            {datasetStatus?.imported.available && (
              <button
                type="button"
                onClick={handleResetImported}
                disabled={busy}
                className="sw-btn px-3 py-1.5 rounded text-xs font-medium flex items-center gap-1.5 cursor-pointer"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  border: '1px solid var(--status-critical)',
                  color: 'var(--status-critical)',
                }}
              >
                <RotateCcw size={13} /> Clear Imported Data
              </button>
            )}
          </div>
        }
      />

      {/* Stepper */}
      <div className="sw-card p-3 flex flex-wrap gap-2">
        {STEPS.map((label, idx) => {
          const num = idx + 1;
          const active = step === num;
          const done = step > num;
          return (
            <button
              key={label}
              type="button"
              disabled={num > step && !(num <= 4 && staged)}
              onClick={() => {
                if (num === 1 || (staged && num <= 4) || (validated && num <= 6)) {
                  setStep(num);
                }
              }}
              className="px-2.5 py-1 rounded text-xs font-medium cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
              style={{
                backgroundColor: active
                  ? 'var(--accent-soft)'
                  : done
                    ? 'rgba(84, 182, 138, 0.12)'
                    : 'var(--bg-elevated)',
                border: `1px solid ${active ? 'var(--border-hover)' : 'var(--border-subtle)'}`,
                color: active
                  ? 'var(--accent-platinum-strong)'
                  : done
                    ? 'var(--status-success)'
                    : 'var(--text-secondary)',
              }}
            >
              {label}
            </button>
          );
        })}
      </div>

      {errorMsg && (
        <div
          className="sw-card p-4 flex items-center gap-2.5 text-xs"
          style={{ borderLeft: '3px solid var(--status-critical)', color: 'var(--status-critical)' }}
        >
          <ShieldAlert size={16} />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* STEP 1: SELECT FILE & DOWNLOAD TEMPLATES */}
      {step === 1 && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 sw-card p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-semibold">Step 1 — Select CSV or Excel (.xlsx) File</div>
              <StatusBadge label="Max File Size: 10 MB" tone="platinum" />
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium" style={{ color: 'var(--text-secondary)' }}>
                Target Dataset Type
              </label>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                {Object.entries(schema?.dataset_types || {}).map(([key, info]) => {
                  const active = datasetType === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => handleDatasetTypeChange(key)}
                      className="sw-btn p-2.5 rounded text-left text-xs cursor-pointer"
                      style={{
                        backgroundColor: active ? 'var(--accent-soft)' : 'var(--bg-elevated)',
                        border: `1px solid ${active ? 'var(--border-hover)' : 'var(--border-subtle)'}`,
                      }}
                    >
                      <div className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                        {info.label}
                      </div>
                      <div className="text-[11px] mt-0.5 line-clamp-2" style={{ color: 'var(--text-secondary)' }}>
                        {info.required.length} required · {info.optional.length} optional cols
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                handleFileSelected(e.dataTransfer.files?.[0]);
              }}
              className="rounded-xl border-2 border-dashed p-8 text-center space-y-3 transition-colors"
              style={{
                backgroundColor: dragActive ? 'var(--accent-soft)' : 'var(--bg-elevated)',
                borderColor: dragActive ? 'var(--accent-platinum)' : 'var(--border-subtle)',
              }}
            >
              <Upload size={28} className="mx-auto" style={{ color: 'var(--accent-platinum)' }} />
              <div className="text-sm font-medium">
                {busy ? 'Parsing & staging upload...' : 'Drag and drop a .csv or .xlsx file here'}
              </div>
              <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Formulas &amp; macros are never executed. Uploaded data goes strictly to isolated user storage.
              </div>
              <label className="inline-block">
                <input
                  type="file"
                  accept=".csv,.xlsx"
                  className="hidden"
                  onChange={(e) => handleFileSelected(e.target.files?.[0])}
                />
                <span
                  className="sw-btn inline-flex items-center gap-1.5 px-4 py-2 rounded text-xs font-semibold cursor-pointer"
                  style={{
                    backgroundColor: 'var(--bg-surface)',
                    border: '1px solid var(--border-hover)',
                    color: 'var(--text-primary)',
                  }}
                >
                  <FileSpreadsheet size={14} /> Browse Files
                </span>
              </label>
            </div>
          </div>

          <div className="sw-card p-5 space-y-4">
            <div className="text-sm font-semibold">Templates &amp; Contract</div>
            {currentSchema && (
              <div className="space-y-3 text-xs">
                <p style={{ color: 'var(--text-secondary)' }}>{currentSchema.description}</p>
                <div className="flex flex-wrap gap-2">
                  <a
                    href={getImportTemplateUrl(datasetType, 'csv')}
                    download
                    className="sw-btn px-3 py-1.5 rounded font-medium flex items-center gap-1.5"
                    style={{
                      backgroundColor: 'var(--bg-elevated)',
                      border: '1px solid var(--border-subtle)',
                      color: 'var(--text-primary)',
                      textDecoration: 'none',
                    }}
                  >
                    <Download size={13} /> {datasetType}.csv
                  </a>
                  <a
                    href={getImportTemplateUrl(datasetType, 'xlsx')}
                    download
                    className="sw-btn px-3 py-1.5 rounded font-medium flex items-center gap-1.5"
                    style={{
                      backgroundColor: 'var(--bg-elevated)',
                      border: '1px solid var(--border-subtle)',
                      color: 'var(--text-primary)',
                      textDecoration: 'none',
                    }}
                  >
                    <Download size={13} /> {datasetType}.xlsx
                  </a>
                </div>
                <div>
                  <div className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>
                    Required Columns:
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {currentSchema.required.map((col) => (
                      <StatusBadge key={col} label={col} tone="platinum" />
                    ))}
                  </div>
                </div>
                <div>
                  <div className="font-semibold mb-1" style={{ color: 'var(--text-secondary)' }}>
                    Optional Columns:
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {currentSchema.optional.map((col) => (
                      <StatusBadge key={col} label={col} tone="neutral" />
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* STEP 2: DATASET TYPE & EXCEL SHEET */}
      {step === 2 && staged && (
        <div className="sw-card p-6 space-y-4">
          <div className="text-sm font-semibold">Step 2 — Confirm Dataset Type &amp; Sheet</div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div className="sw-elevated p-4 space-y-2">
              <div className="font-semibold">Selected File</div>
              <div>Filename: <strong>{staged.filename}</strong></div>
              <div>Total Detected Rows: <strong>{staged.total_rows}</strong></div>
              <div>Detected Headers: <strong>{staged.detected_columns.length}</strong></div>
            </div>
            <div className="sw-elevated p-4 space-y-3">
              <div>
                <label className="block font-semibold mb-1">Dataset Type</label>
                <select
                  value={datasetType}
                  onChange={(e) => handleDatasetTypeChange(e.target.value)}
                  className="w-full px-3 py-2 rounded text-xs"
                  style={{
                    backgroundColor: 'var(--bg-surface)',
                    border: '1px solid var(--border-subtle)',
                    color: 'var(--text-primary)',
                  }}
                >
                  {Object.entries(schema?.dataset_types || {}).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v.label} ({k})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block font-semibold mb-1">Sheet Selection</label>
                <select
                  value={sheetName}
                  onChange={(e) => setSheetName(e.target.value)}
                  className="w-full px-3 py-2 rounded text-xs"
                  style={{
                    backgroundColor: 'var(--bg-surface)',
                    border: '1px solid var(--border-subtle)',
                    color: 'var(--text-primary)',
                  }}
                >
                  {staged.sheet_names.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>
          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(1)}
              className="sw-btn px-3 py-1.5 rounded text-xs cursor-pointer"
              style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)' }}
            >
              Back
            </button>
            <button
              type="button"
              onClick={() => setStep(3)}
              className="sw-btn px-4 py-1.5 rounded text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
              style={{ backgroundColor: 'var(--accent-soft)', border: '1px solid var(--border-hover)' }}
            >
              Next: Column Mapping <ArrowRight size={13} />
            </button>
          </div>
        </div>
      )}

      {/* STEP 3: COLUMN MAPPING */}
      {step === 3 && staged && currentSchema && (
        <div className="sw-card p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-sm font-semibold">Step 3 — Column Mapping ({currentSchema.label})</div>
              <div className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                Verify automatic matches or map columns manually. Unmapped columns are ignored safely.
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {missingReq.length === 0 ? (
                <StatusBadge label="All Required Fields Mapped" tone="success" />
              ) : (
                <StatusBadge label={`Missing Required: ${missingReq.join(', ')}`} tone="critical" />
              )}
              {unmappedCols.length > 0 && (
                <StatusBadge label={`${unmappedCols.length} Unmapped`} tone="warning" />
              )}
            </div>
          </div>

          <div className="sw-table-wrap">
            <table className="sw-table">
              <thead>
                <tr>
                  <th>Source Header</th>
                  <th>Sample Value (Row 1)</th>
                  <th>Target StockWise Field</th>
                  <th>Requirement</th>
                </tr>
              </thead>
              <tbody>
                {staged.detected_columns.map((col) => {
                  const target = mapping[col] || '__ignore__';
                  const isReq = currentSchema.required.includes(target);
                  return (
                    <tr key={col}>
                      <td className="font-semibold">{col}</td>
                      <td className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                        {staged.preview_rows[0]?.[col] || '—'}
                      </td>
                      <td>
                        <select
                          value={target}
                          onChange={(e) =>
                            setMapping((prev) => ({ ...prev, [col]: e.target.value }))
                          }
                          className="px-2.5 py-1 rounded text-xs"
                          style={{
                            backgroundColor: 'var(--bg-elevated)',
                            border: '1px solid var(--border-subtle)',
                            color: 'var(--text-primary)',
                          }}
                        >
                          <option value="__ignore__">— Ignore Column —</option>
                          <optgroup label="Required Fields">
                            {currentSchema.required.map((f) => (
                              <option key={f} value={f}>
                                {f} *
                              </option>
                            ))}
                          </optgroup>
                          <optgroup label="Optional Fields">
                            {currentSchema.optional.map((f) => (
                              <option key={f} value={f}>
                                {f}
                              </option>
                            ))}
                          </optgroup>
                        </select>
                      </td>
                      <td>
                        {target === '__ignore__' ? (
                          <StatusBadge label="Unmapped" tone="neutral" />
                        ) : isReq ? (
                          <StatusBadge label="Required" tone="platinum" />
                        ) : (
                          <StatusBadge label="Optional" tone="blue" />
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(2)}
              className="sw-btn px-3 py-1.5 rounded text-xs cursor-pointer"
              style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)' }}
            >
              Back
            </button>
            <button
              type="button"
              onClick={() => setStep(4)}
              className="sw-btn px-4 py-1.5 rounded text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
              style={{ backgroundColor: 'var(--accent-soft)', border: '1px solid var(--border-hover)' }}
            >
              Next: Data Preview <ArrowRight size={13} />
            </button>
          </div>
        </div>
      )}

      {/* STEP 4: DATA PREVIEW */}
      {step === 4 && staged && (
        <div className="sw-card p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-sm font-semibold">Step 4 — Raw File Data Preview</div>
              <div className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                Showing first {staged.preview_rows.length} of {staged.total_rows} rows before type &amp; integrity checks.
              </div>
            </div>
            <StatusBadge label={`${staged.total_rows} Total Rows`} tone="platinum" />
          </div>

          <div className="sw-table-wrap">
            <table className="sw-table">
              <thead>
                <tr>
                  {staged.detected_columns.map((c) => (
                    <th key={c}>{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {staged.preview_rows.map((r, i) => (
                  <tr key={i}>
                    {staged.detected_columns.map((c) => (
                      <td key={c}>{r[c] || '—'}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(3)}
              className="sw-btn px-3 py-1.5 rounded text-xs cursor-pointer"
              style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)' }}
            >
              Back to Mapping
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handleValidate}
              className="sw-btn px-4 py-1.5 rounded text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
              style={{ backgroundColor: 'var(--accent-soft)', border: '1px solid var(--border-hover)' }}
            >
              {busy ? 'Validating...' : 'Run Validation Checks'} <ArrowRight size={13} />
            </button>
          </div>
        </div>
      )}

      {/* STEP 5: VALIDATION REPORT */}
      {step === 5 && validated && (
        <div className="sw-card p-6 space-y-4">
          <div className="text-sm font-semibold">Step 5 — Strict Schema &amp; Referential Validation</div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="sw-elevated p-3">
              <div style={{ color: 'var(--text-secondary)' }}>Valid Rows</div>
              <div className="text-lg font-semibold mt-0.5" style={{ color: 'var(--status-success)' }}>
                {validated.valid_rows}
              </div>
            </div>
            <div className="sw-elevated p-3">
              <div style={{ color: 'var(--text-secondary)' }}>Rejected Rows</div>
              <div className="text-lg font-semibold mt-0.5" style={{ color: validated.rejected_rows > 0 ? 'var(--status-critical)' : 'var(--text-primary)' }}>
                {validated.rejected_rows}
              </div>
            </div>
            <div className="sw-elevated p-3">
              <div style={{ color: 'var(--text-secondary)' }}>Duplicates</div>
              <div className="text-lg font-semibold mt-0.5">{validated.duplicates_count}</div>
            </div>
            <div className="sw-elevated p-3">
              <div style={{ color: 'var(--text-secondary)' }}>Missing Values</div>
              <div className="text-lg font-semibold mt-0.5">{validated.missing_values_count}</div>
            </div>
          </div>

          {validated.warnings.map((w, idx) => (
            <div
              key={idx}
              className="sw-elevated p-3 flex items-center gap-2 text-xs"
              style={{ borderLeft: '3px solid var(--status-warning)' }}
            >
              <AlertTriangle size={14} style={{ color: 'var(--status-warning)' }} />
              <span>{w}</span>
            </div>
          ))}

          {validated.errors_preview.length > 0 && (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold" style={{ color: 'var(--status-critical)' }}>
                  Row-Level Rejection Details (Never silently discarded)
                </span>
                <a
                  href={getImportErrorsUrl(validated.validation_id)}
                  download
                  className="text-xs font-medium underline"
                  style={{ color: 'var(--accent-platinum-strong)' }}
                >
                  Download Full Error CSV
                </a>
              </div>
              <div className="sw-table-wrap">
                <table className="sw-table">
                  <thead>
                    <tr>
                      <th>Row #</th>
                      <th>Validation Errors</th>
                    </tr>
                  </thead>
                  <tbody>
                    {validated.errors_preview.map((err) => (
                      <tr key={err.row_number}>
                        <td className="font-semibold tabular-nums">Row {err.row_number}</td>
                        <td style={{ color: 'var(--status-critical)' }}>{err.errors.join(' · ')}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(3)}
              className="sw-btn px-3 py-1.5 rounded text-xs cursor-pointer"
              style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)' }}
            >
              Adjust Mapping
            </button>
            <button
              type="button"
              disabled={validated.valid_rows === 0}
              onClick={() => setStep(6)}
              className="sw-btn px-4 py-1.5 rounded text-xs font-semibold flex items-center gap-1.5 cursor-pointer disabled:opacity-40"
              style={{ backgroundColor: 'var(--accent-soft)', border: '1px solid var(--border-hover)' }}
            >
              Continue to Confirmation <ArrowRight size={13} />
            </button>
          </div>
        </div>
      )}

      {/* STEP 6: EXPLICIT IMPORT CONFIRMATION */}
      {step === 6 && validated && (
        <div className="sw-card p-6 space-y-4" style={{ borderLeft: '3px solid var(--accent-platinum)' }}>
          <div className="text-sm font-semibold">Step 6 — Explicit Import Confirmation</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div className="sw-elevated p-3 space-y-1">
              <div>File Name: <strong>{validated.filename}</strong></div>
              <div>Dataset Type: <strong>{validated.dataset_type}</strong></div>
              <div>Sheet: <strong>{validated.sheet_name}</strong></div>
            </div>
            <div className="sw-elevated p-3 space-y-1">
              <div>Valid Rows to Commit: <strong style={{ color: 'var(--status-success)' }}>{validated.valid_rows}</strong></div>
              <div>Rejected Rows Excluded: <strong style={{ color: 'var(--status-critical)' }}>{validated.rejected_rows}</strong></div>
              <div>Destination: <strong>User Imported Dataset (Demo Untouched)</strong></div>
            </div>
          </div>
          <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
            Confirming will transactionally insert the {validated.valid_rows} validated rows into isolated SQLite storage and recompute compatible analytics.
          </div>
          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(5)}
              className="sw-btn px-3 py-1.5 rounded text-xs cursor-pointer"
              style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)' }}
            >
              Back
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handleCommit}
              className="sw-btn px-4 py-2 rounded text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
              style={{
                backgroundColor: 'rgba(84, 182, 138, 0.18)',
                border: '1px solid var(--status-success)',
                color: 'var(--status-success)',
              }}
            >
              <CheckCircle2 size={14} /> {busy ? 'Committing Transaction...' : 'Confirm & Commit Import'}
            </button>
          </div>
        </div>
      )}

      {/* STEP 7: IMPORT RESULTS */}
      {step === 7 && committed && (
        <div className="sw-card p-6 space-y-4" style={{ borderLeft: '3px solid var(--status-success)' }}>
          <div className="flex items-center gap-2 text-sm font-semibold" style={{ color: 'var(--status-success)' }}>
            <CheckCircle2 size={18} /> Import Committed Successfully
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div className="sw-elevated p-3">
              <div style={{ color: 'var(--text-secondary)' }}>Status</div>
              <div className="text-base font-semibold mt-0.5">{committed.status}</div>
            </div>
            <div className="sw-elevated p-3">
              <div style={{ color: 'var(--text-secondary)' }}>Imported Rows</div>
              <div className="text-base font-semibold mt-0.5" style={{ color: 'var(--status-success)' }}>
                {committed.imported_rows}
              </div>
            </div>
            <div className="sw-elevated p-3">
              <div style={{ color: 'var(--text-secondary)' }}>Rejected Rows</div>
              <div className="text-base font-semibold mt-0.5">{committed.rejected_rows}</div>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={onSwitchToImported}
              className="sw-btn px-4 py-2 rounded text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
              style={{ backgroundColor: 'var(--accent-soft)', border: '1px solid var(--border-hover)' }}
            >
              <Database size={14} /> Switch to Imported Dataset Dashboard
            </button>
            {committed.rejected_rows > 0 && (
              <a
                href={getImportErrorsUrl(committed.validation_id)}
                download
                className="sw-btn px-4 py-2 rounded text-xs font-medium flex items-center gap-1.5"
                style={{
                  backgroundColor: 'var(--bg-elevated)',
                  border: '1px solid var(--border-subtle)',
                  color: 'var(--text-primary)',
                  textDecoration: 'none',
                }}
              >
                <Download size={14} /> Download Error Report (CSV)
              </a>
            )}
            <button
              type="button"
              onClick={() => {
                setStaged(null);
                setValidated(null);
                setCommitted(null);
                setStep(1);
              }}
              className="sw-btn px-4 py-2 rounded text-xs cursor-pointer"
              style={{ backgroundColor: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)' }}
            >
              Import Another Sheet
            </button>
          </div>
        </div>
      )}

      {/* Dataset Inventory & Import History Ledger */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="sw-card p-5 space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Database size={15} style={{ color: 'var(--accent-platinum)' }} />
            User Imported Dataset Completeness
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
            {Object.entries(datasetStatus?.imported.counts || {}).map(([tbl, cnt]) => (
              <div key={tbl} className="sw-elevated p-2.5">
                <div className="text-[10px] uppercase tracking-wider" style={{ color: 'var(--text-secondary)' }}>
                  {tbl.replace('_', ' ')}
                </div>
                <div className="text-sm font-semibold tabular-nums mt-0.5">{cnt.toLocaleString()}</div>
              </div>
            ))}
          </div>
        </div>

        <div className="sw-card p-5 space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <History size={15} style={{ color: 'var(--accent-platinum)' }} />
            Import History Ledger
          </div>
          {(datasetStatus?.history || []).length === 0 ? (
            <div className="text-xs py-4" style={{ color: 'var(--text-secondary)' }}>
              No user imports committed yet. Demo dataset remains active and untouched.
            </div>
          ) : (
            <div className="sw-table-wrap">
              <table className="sw-table">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>File</th>
                    <th>Type</th>
                    <th className="text-right">Valid / Rej</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {(datasetStatus?.history || []).slice(0, 6).map((h) => (
                    <tr key={h.id}>
                      <td className="tabular-nums text-[11px]">{h.timestamp}</td>
                      <td className="font-medium max-w-[140px] truncate">{h.filename}</td>
                      <td>{h.dataset_type}</td>
                      <td className="text-right tabular-nums">
                        {h.imported_rows} / {h.rejected_rows}
                      </td>
                      <td><StatusBadge label={h.status} tone="success" /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
