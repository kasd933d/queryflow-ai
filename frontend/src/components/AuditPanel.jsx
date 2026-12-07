import { Loader2, X } from 'lucide-react';
import { IntentBadge, StatusBadge } from './Badges.jsx';
import SqlBlock from './SqlBlock.jsx';

function formatTime(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function LogEntry({ entry }) {
  return (
    <li
      className="px-4 py-3"
      style={{ borderBottom: '1px solid var(--qf-line-soft)' }}
    >
      <div className="flex items-center gap-2">
        <span className="qf-stamp">{formatTime(entry.created_at)}</span>
        <IntentBadge intent={entry.intent_type} />
        <span className="ml-auto">
          <StatusBadge status={entry.execution_status} />
        </span>
      </div>
      <p className="qf-clamp-3 mt-1.5 text-[12.5px]" style={{ color: 'var(--qf-muted)' }} title={entry.user_prompt}>
        {entry.user_prompt}
      </p>
      {entry.generated_sql && <SqlBlock sql={entry.generated_sql} label="Generated SQL" />}
    </li>
  );
}

export default function AuditPanel({ items, total, loading, error, onRefresh, onLoadMore, hasMore, onClose }) {
  return (
    <div className="flex h-full flex-col" style={{ background: 'var(--qf-panel)' }}>
      <div
        className="flex items-center gap-2 px-4 py-3"
        style={{ borderBottom: '1px solid var(--qf-line-soft)' }}
      >
        <h2 className="qf-section-title">Audit log</h2>
        <span className="qf-stamp">{total} entries</span>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close audit log"
          className="qf-icon-btn ml-auto h-7 w-7"
        >
          <X size={14} />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {loading && items.length === 0 && (
          <div className="flex items-center gap-2 px-4 py-6 text-[12px]" style={{ color: 'var(--qf-muted)' }}>
            <Loader2 size={13} className="qf-spin" /> Loading history…
          </div>
        )}
        {error && (
          <div className="qf-error-card m-3 text-[12px]">
            <p>{error}</p>
            <button type="button" onClick={onRefresh} className="mt-1 font-semibold underline">
              Try again
            </button>
          </div>
        )}
        {!loading && !error && items.length === 0 && (
          <p className="px-4 py-6 text-[12px]" style={{ color: 'var(--qf-muted)' }}>
            No actions recorded yet.
          </p>
        )}
        <ul className="qf-list">
          {items.map((entry) => (
            <LogEntry key={entry.id} entry={entry} />
          ))}
        </ul>
        {hasMore && (
          <div className="p-3">
            <button
              type="button"
              onClick={onLoadMore}
              disabled={loading}
              className="qf-btn qf-btn--sm w-full"
            >
              {loading ? <Loader2 size={13} className="qf-spin" /> : null}
              Load more
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
