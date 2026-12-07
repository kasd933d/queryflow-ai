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
    <div className="qf-card qf-card--flush mt-3.5 overflow-hidden">
      <div
        className="flex items-center gap-2 px-4 py-3"
        style={{ borderBottom: '1px solid var(--qf-line-soft)' }}
      >
        <h3 className="text-[14px] font-medium">
          Review new <span className="qf-mono">{preview.target_table}</span> record
        </h3>
        <span className="ml-auto">
          <Chip state={state} />
        </span>
      </div>

      <div className="space-y-3.5 px-4 py-4">
        {state === 'saved' && (
          <div
            className="flex items-center gap-2 rounded-lg px-3 py-2 text-[12px]"
            style={{ background: 'var(--qf-ok-wash)', color: 'var(--qf-ok)' }}
          >
            <CheckCircle2 size={14} />
            Inserted into {preview.target_table} — new ID #{insertedId}
          </div>
        )}
        {state === 'cancelled' && (
          <div
            className="rounded-lg px-3 py-2 text-[12px]"
            style={{ background: 'var(--qf-sunken)', color: 'var(--qf-muted)' }}
          >
            Nothing was written to MySQL.
          </div>
        )}
        {state === 'expired' && (
          <div className="qf-error-card flex flex-wrap items-center gap-2 !py-2 text-[12px]">
            <span>This preview is no longer valid. Ask again to get a fresh one.</span>
            {onAskAgain && (
              <button type="button" onClick={onAskAgain} className="inline-flex items-center gap-1 font-semibold underline">
                <RotateCcw size={11} /> Ask again
              </button>
            )}
          </div>
        )}

        {banner && !locked && (
          <div className="qf-error-card flex items-start gap-2 !py-2 text-[12px]">
            <AlertTriangle size={13} className="mt-0.5 shrink-0" />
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
                <label htmlFor={inputId} className="qf-label flex items-center gap-1.5">
                  {field.label}
                  {field.required && <span style={{ color: 'var(--qf-danger)' }}>*</span>}
                  {field.read_only && (
                    <span className="qf-toggle-small normal-case tracking-normal">computed</span>
                  )}
                </label>

                {field.options && field.options.length > 0 ? (
                  <select
                    id={inputId}
                    value={values[field.column] || ''}
                    disabled={locked || field.read_only}
                    onChange={(event) => setValue(field.column, event.target.value)}
                    className="qf-select w-full"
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
                    className="qf-input"
                    style={
                      showError
                        ? { borderColor: 'var(--qf-danger)', boxShadow: '0 0 0 3px var(--qf-danger-wash)' }
                        : undefined
                    }
                  />
                )}

                {showError && (
                  <p id={`${inputId}-error`} className="qf-field-error">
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
          className="qf-disclosure"
        >
          {showSql ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
          SQL preview
        </button>
        {showSql && (
          <pre className="qf-sql-body qf-sql">{preview.sql_preview}</pre>
        )}
      </div>

      <div
        className="flex flex-wrap items-center gap-2 px-4 py-3"
        style={{ borderTop: '1px solid var(--qf-line-soft)', background: 'var(--qf-bg)' }}
      >
        <button type="button" onClick={confirm} disabled={!canSubmit} className="qf-btn qf-btn--primary">
          {submitting && <Loader2 size={13} className="qf-spin" />}
          Confirm &amp; Insert into MySQL
        </button>
        <button type="button" onClick={cancel} disabled={locked || submitting} className="qf-btn">
          Cancel
        </button>
        {!locked && Object.keys(clientErrors).length > 0 && (
          <span className="qf-stamp">Fill the highlighted fields to continue.</span>
        )}
      </div>
    </div>
  );
}
