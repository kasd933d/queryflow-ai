const INTENT_STYLES = {
  AMBIGUOUS: 'qf-chip qf-chip--warn',
  READ: 'qf-chip qf-chip--read',
  INSERT: 'qf-chip qf-chip--ok',
  UNSUPPORTED: 'qf-chip',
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
    <span className={INTENT_STYLES[intent] || INTENT_STYLES.UNSUPPORTED}>
      {INTENT_LABELS[intent] || intent}
    </span>
  );
}

const STATUS_STYLES = {
  SUCCESS: 'qf-chip qf-chip--ok',
  CLARIFICATION: 'qf-chip qf-chip--warn',
  PENDING_CONFIRMATION: 'qf-chip qf-chip--warn',
  FAILED: 'qf-chip qf-chip--danger',
  BLOCKED: 'qf-chip qf-chip--danger',
  CANCELLED: 'qf-chip',
  EXPIRED: 'qf-chip',
};

export function StatusBadge({ status }) {
  if (!status) return null;
  return (
    <span className={STATUS_STYLES[status] || STATUS_STYLES.CANCELLED}>
      {status.replace('_', ' ')}
    </span>
  );
}

const CHIP_STYLES = {
  pending: 'qf-chip qf-chip--warn',
  saved: 'qf-chip qf-chip--ok',
  cancelled: 'qf-chip',
  expired: 'qf-chip qf-chip--danger',
};

const CHIP_LABELS = {
  pending: 'Pending',
  saved: 'Saved',
  cancelled: 'Cancelled',
  expired: 'Expired',
};

export function Chip({ state }) {
  return <span className={CHIP_STYLES[state] || CHIP_STYLES.cancelled}>{CHIP_LABELS[state] || state}</span>;
}
