import { useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Loader2, RotateCcw } from 'lucide-react';
import { api } from '../api/client';
import { Chip } from './Badges.jsx';
import { editableValues, isCardSubmittable, validateFields } from '../utils/validation.js';

function newIdempotencyKey() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `qf-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

// One key per preview, kept outside the component: a remount, a network failure
// and another click on Confirm all resend the same key, so MySQL sees one insert.
const idempotencyKeys = new Map();

function idempotencyKeyFor(previewId) {
  const existing = idempotencyKeys.get(previewId);
  if (existing) return existing;
  const key = newIdempotencyKey();
  idempotencyKeys.set(previewId, key);
  return key;
}

function initialValues(fields) {
  return Object.fromEntries(
    fields.map((field) => [
      field.column,
      field.value === null || field.value === undefined ? '' : String(field.value),
    ]),
  );
}

/** Field errors the server already found while building the preview. */
function initialErrors(fields) {
  return Object.fromEntries(fields.filter((field) => field.error).map((field) => [field.column, field.error]));
}

export default function InsertPreviewCard({ preview, onRefresh, onAskAgain }) {
  const fields = preview.fields || [];
  const [values, setValues] = useState(() => initialValues(fields));
  const [touched, setTouched] = useState(() => new Set(preview.missing_required_fields || []));
  const [serverErrors, setServerErrors] = useState(() => initialErrors(fields));
  const [state, setState] = useState('pending');
  const [submitting, setSubmitting] = useState(false);
  const [insertedId, setInsertedId] = useState(null);
  const [banner, setBanner] = useState(null);
  const [showSql, setShowSql] = useState(false);
  const idempotencyKey = idempotencyKeyFor(preview.preview_id);

  const clientErrors = validateFields(fields, values);
  const errors = { ...clientErrors, ...serverErrors };
  const locked = state !== 'pending';
  const canSubmit = !locked && !submitting && isCardSubmittable(fields, values, serverErrors);

  const setValue = (column, value) => {
    setValues((current) => ({ ...current, [column]: value }));
    setServerErrors((current) => {
      if (!current[column]) return current;
      const next = { ...current };
      delete next[column];
      return next;
    });
  };

  const confirm = async () => {
    if (!canSubmit) return;
    setSubmitting(true);
    setBanner(null);
    try {
      const response = await api.executeInsert({
        preview_id: preview.preview_id,
        target_table: preview.target_table,
        values: editableValues(fields, values),
        idempotency_key: idempotencyKey,
      });
      setState('saved');
      setInsertedId(response.inserted_id);
      if (onRefresh) onRefresh();
    } catch (error) {
      if (error.status === 410 || error.code === 'PREVIEW_EXPIRED') {
        setState('expired');
      } else if (error.fields && Object.keys(error.fields).length > 0) {
        setServerErrors(error.fields);
        setBanner(error.message);
      } else {
        setBanner(error.message);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const cancel = async () => {
    if (locked) return;
    setSubmitting(true);
    try {
      await api.cancelInsert({ preview_id: preview.preview_id });
      setState('cancelled');
      if (onRefresh) onRefresh();
    } catch (error) {
      setBanner(error.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="qf-card mt-3 overflow-hidden">
      <div className="flex items-center gap-2 border-b border-slate-200 px-4 py-3 dark:border-slate-800">
        <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
          Review new {preview.target_table} record
        </h3>
        <span className="ml-auto">
          <Chip state={state} />
        </span>
      </div>

      <div className="space-y-3 px-4 py-4">
        {state === 'saved' && (
          <div className="flex items-center gap-2 rounded-lg bg-emerald-50 px-3 py-2 text-xs text-emerald-800 dark:bg-emerald-500/10 dark:text-emerald-300">
            <CheckCircle2 size={14} />
            Inserted into {preview.target_table} — new ID #{insertedId}
          </div>
        )}
        {state === 'cancelled' && (
          <div className="rounded-lg bg-slate-100 px-3 py-2 text-xs text-slate-600 dark:bg-slate-800 dark:text-slate-300">
            Nothing was written to MySQL.
          </div>
        )}
        {state === 'expired' && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-800 dark:bg-rose-500/10 dark:text-rose-300">
            <span>This preview is no longer valid. Ask again to get a fresh one.</span>
            {onAskAgain && (
              <button
                type="button"
                onClick={onAskAgain}
                className="inline-flex items-center gap-1 font-semibold underline"
              >
                <RotateCcw size={12} /> Ask again
              </button>
            )}
          </div>
        )}

        {banner && !locked && (
          <div className="flex items-start gap-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-800 dark:bg-rose-500/10 dark:text-rose-300">
            <AlertTriangle size={14} className="mt-0.5 shrink-0" />
            <span>{banner}</span>
          </div>
        )}

        <div className="grid gap-3 sm:grid-cols-2">
          {fields.map((field) => {
            const error = errors[field.column];
            const showError = Boolean(error) && (touched.has(field.column) || Boolean(serverErrors[field.column]));
            const inputId = `insert-${field.column}`;
            return (
              <div key={field.column} className={field.read_only ? 'sm:col-span-2' : ''}>
                <label
                  htmlFor={inputId}
                  className="mb-1 flex items-center gap-1 text-xs font-medium text-slate-600 dark:text-slate-300"
                >
                  {field.label}
                  {field.required && <span className="text-rose-500">*</span>}
                  {field.read_only && (
                    <span className="rounded bg-slate-100 px-1 text-[10px] text-slate-500 dark:bg-slate-800">
                      computed
                    </span>
                  )}
                </label>

                {field.options && field.options.length > 0 ? (
                  <select
                    id={inputId}
                    value={values[field.column] || ''}
                    disabled={locked || field.read_only}
                    onChange={(event) => setValue(field.column, event.target.value)}
                    className="qf-input"
                  >
                    {field.options.map((option) => (
                      <option key={option} value={option}>
                        {option}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    id={inputId}
                    type={field.input_type || 'text'}
                    inputMode={field.input_type === 'number' ? 'decimal' : undefined}
                    value={values[field.column] || ''}
                    disabled={locked || field.read_only}
                    maxLength={field.max_length || undefined}
                    aria-invalid={showError ? 'true' : undefined}
                    aria-describedby={showError ? `${inputId}-error` : undefined}
                    onChange={(event) => setValue(field.column, event.target.value)}
                    onBlur={() => setTouched((current) => new Set(current).add(field.column))}
                    className={`qf-input ${
                      field.read_only ? 'bg-slate-100 text-slate-500 dark:bg-slate-800' : ''
                    } ${showError ? 'border-rose-400 focus:border-rose-500 focus:ring-rose-500/30' : ''}`}
                  />
                )}

                {showError && (
                  <p id={`${inputId}-error`} className="mt-1 text-[11px] text-rose-600 dark:text-rose-400">
                    {error}
                  </p>
                )}
              </div>
            );
          })}
        </div>

        <button
          type="button"
          onClick={() => setShowSql((current) => !current)}
          aria-expanded={showSql}
          className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 dark:text-indigo-400"
        >
          {showSql ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          SQL preview
        </button>
        {showSql && (
          <pre className="overflow-x-auto whitespace-pre-wrap break-words rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs text-slate-700 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200">
            {preview.sql_preview}
          </pre>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 bg-slate-50 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/60">
        <button type="button" onClick={confirm} disabled={!canSubmit} className="qf-button-primary">
          {submitting && <Loader2 size={14} className="animate-spin" />}
          Confirm &amp; Insert into MySQL
        </button>
        <button type="button" onClick={cancel} disabled={locked || submitting} className="qf-button-secondary">
          Cancel
        </button>
        {!locked && Object.keys(clientErrors).length > 0 && (
          <span className="text-[11px] text-slate-500">Fill the highlighted fields to continue.</span>
        )}
      </div>
    </div>
  );
}
