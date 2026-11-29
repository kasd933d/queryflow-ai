const INTENT_STYLES = {
  AMBIGUOUS: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  READ: 'bg-indigo-100 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300',
  INSERT: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300',
  UNSUPPORTED: 'bg-slate-200 text-slate-700 dark:bg-slate-700/60 dark:text-slate-300',
};

const INTENT_LABELS = {
  AMBIGUOUS: 'Clarify',
  READ: 'Read',
  INSERT: 'Insert',
  UNSUPPORTED: 'Unsupported',
};

export function IntentBadge({ intent }) {
  if (!intent) return null;
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
        INTENT_STYLES[intent] || INTENT_STYLES.UNSUPPORTED
      }`}
    >
      {INTENT_LABELS[intent] || intent}
    </span>
  );
}

const STATUS_STYLES = {
  SUCCESS: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300',
  CLARIFICATION: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  PENDING_CONFIRMATION: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  FAILED: 'bg-rose-100 text-rose-800 dark:bg-rose-500/15 dark:text-rose-300',
  BLOCKED: 'bg-rose-100 text-rose-800 dark:bg-rose-500/15 dark:text-rose-300',
  CANCELLED: 'bg-slate-200 text-slate-600 dark:bg-slate-700/60 dark:text-slate-400',
  EXPIRED: 'bg-slate-200 text-slate-600 dark:bg-slate-700/60 dark:text-slate-400',
};

export function StatusBadge({ status }) {
  if (!status) return null;
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold tracking-wide ${
        STATUS_STYLES[status] || STATUS_STYLES.CANCELLED
      }`}
    >
      {status.replace('_', ' ')}
    </span>
  );
}

const CHIP_STYLES = {
  pending: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  saved: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300',
  cancelled: 'bg-slate-200 text-slate-600 dark:bg-slate-700/60 dark:text-slate-300',
  expired: 'bg-rose-100 text-rose-800 dark:bg-rose-500/15 dark:text-rose-300',
};

const CHIP_LABELS = {
  pending: 'Pending',
  saved: 'Saved',
  cancelled: 'Cancelled',
  expired: 'Expired',
};

export function Chip({ state }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${
        CHIP_STYLES[state] || CHIP_STYLES.cancelled
      }`}
    >
      {CHIP_LABELS[state] || state}
    </span>
  );
}
