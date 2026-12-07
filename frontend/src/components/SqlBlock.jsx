import { useState } from 'react';
import { Check, ChevronDown, ChevronRight, Copy } from 'lucide-react';

export default function SqlBlock({ sql, params = [], label = 'View Generated SQL' }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  if (!sql) return null;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(sql);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="mt-3">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="qf-disclosure"
      >
        {open ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
        {label}
      </button>
      {open && (
        <div className="qf-sql">
          <div className="qf-sql-head">
            <span className="qf-eyebrow">SQL</span>
            <button
              type="button"
              onClick={copy}
              aria-label="Copy SQL"
              className="qf-btn qf-btn--quiet qf-btn--sm h-6 min-h-0 gap-1 px-1.5 text-[10.5px]"
            >
              {copied ? <Check size={11} /> : <Copy size={11} />}
              {copied ? 'Copied' : 'Copy'}
            </button>
          </div>
          <pre className="qf-sql-body">{sql}</pre>
          {params.length > 0 && (
            <div>
              <span className="qf-eyebrow block px-3 pt-2">Parameters</span>
              <pre className="qf-sql-params">{JSON.stringify(params)}</pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
