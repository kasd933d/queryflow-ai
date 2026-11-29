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
        className="inline-flex items-center gap-1.5 rounded-lg text-xs font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-400"
      >
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        {label}
      </button>
      {open && (
        <div className="mt-2 rounded-lg border border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-950">
          <div className="flex items-center justify-between border-b border-slate-200 px-3 py-1.5 dark:border-slate-800">
            <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">SQL</span>
            <button
              type="button"
              onClick={copy}
              aria-label="Copy SQL"
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] text-slate-500 hover:bg-slate-200 hover:text-slate-800 dark:hover:bg-slate-800 dark:hover:text-slate-100"
            >
              {copied ? <Check size={12} /> : <Copy size={12} />}
              {copied ? 'Copied' : 'Copy'}
            </button>
          </div>
          <pre className="overflow-x-auto whitespace-pre-wrap break-words px-3 py-2 font-mono text-xs text-slate-700 dark:text-slate-200">
            {sql}
          </pre>
          {params.length > 0 && (
            <div className="border-t border-slate-200 px-3 py-2 dark:border-slate-800">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Parameters
              </span>
              <pre className="mt-1 overflow-x-auto whitespace-pre-wrap break-words font-mono text-xs text-slate-600 dark:text-slate-300">
                {JSON.stringify(params)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
