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
    <li className="border-b border-slate-200 px-4 py-3 last:border-b-0 dark:border-slate-800">
      <div className="flex items-center gap-2">
        <span className="text-[11px] text-slate-500">{formatTime(entry.created_at)}</span>
        <IntentBadge intent={entry.intent_type} />
        <span className="ml-auto">
          <StatusBadge status={entry.execution_status} />
        </span>
      </div>
      <p className="mt-1.5 line-clamp-3 text-xs text-slate-700 dark:text-slate-300" title={entry.user_prompt}>
        {entry.user_prompt}
      </p>
      {entry.generated_sql && <SqlBlock sql={entry.generated_sql} label="Generated SQL" />}
    </li>
  );
}

export default function AuditPanel({ items, total, loading, error, onRefresh, onLoadMore, hasMore, onClose }) {
  return (
    <div className="flex h-full flex-col bg-white dark:bg-slate-900">
      <div className="flex items-center gap-2 border-b border-slate-200 px-4 py-3 dark:border-slate-800">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-white">Audit log</h2>
        <span className="text-[11px] text-slate-500">{total} entries</span>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close audit log"
          className="qf-icon-button ml-auto h-7 w-7"
        >
          <X size={14} />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {loading && items.length === 0 && (
          <div className="flex items-center gap-2 px-4 py-6 text-xs text-slate-500">
            <Loader2 size={14} className="animate-spin" /> Loading history…
          </div>
        )}
        {error && (
          <div className="m-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300">
            <p>{error}</p>
            <button type="button" onClick={onRefresh} className="mt-1 font-semibold underline">
              Try again
            </button>
          </div>
        )}
        {!loading && !error && items.length === 0 && (
          <p className="px-4 py-6 text-xs text-slate-500">No actions recorded yet.</p>
        )}
        <ul>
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
              className="qf-button-secondary w-full text-xs"
            >
              {loading ? <Loader2 size={14} className="animate-spin" /> : null}
              Load more
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
