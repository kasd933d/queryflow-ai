import { Database, History, LogOut, Menu, Moon, RefreshCw, Sparkles, Sun } from 'lucide-react';

function Disconnected({ onRetry }) {
  return (
    <div className="flex items-center gap-2 text-xs text-rose-600 dark:text-rose-400">
      <span className="h-2 w-2 rounded-full bg-rose-500" aria-hidden="true" />
      <span>Disconnected</span>
      <button
        type="button"
        onClick={onRetry}
        className="inline-flex items-center gap-1 rounded border border-rose-300 px-1.5 py-0.5 font-medium hover:bg-rose-50 dark:border-rose-500/40 dark:hover:bg-rose-500/10"
      >
        <RefreshCw size={12} /> Retry
      </button>
    </div>
  );
}

function ConnectionIndicator({ health, loading, error, onRetry }) {
  if (error) return <Disconnected onRetry={onRetry} />;

  if (loading && !health) {
    return (
      <div className="flex items-center gap-2 text-xs text-slate-500">
        <span className="h-2 w-2 animate-pulse rounded-full bg-slate-400" aria-hidden="true" />
        <span>Checking MySQL…</span>
      </div>
    );
  }

  if (health && health.database && health.database.connected) {
    const { name, latency_ms: latency } = health.database;
    return (
      <div className="flex items-center gap-2 text-xs text-emerald-700 dark:text-emerald-400">
        <span className="h-2 w-2 rounded-full bg-emerald-500" aria-hidden="true" />
        <span className="truncate">
          MySQL connected · {name}
          {latency !== null && latency !== undefined ? ` · ${Math.round(latency)} ms` : ''}
        </span>
      </div>
    );
  }

  if (health && health.status === 'degraded') {
    return (
      <div className="flex items-center gap-2 text-xs text-amber-700 dark:text-amber-400">
        <span className="h-2 w-2 rounded-full bg-amber-500" aria-hidden="true" />
        <span>Degraded</span>
      </div>
    );
  }

  // `/api/health` reports "down" (never "degraded") when MySQL is unreachable.
  return <Disconnected onRetry={onRetry} />;
}

export default function Header({
  health,
  healthLoading,
  healthError,
  onRetryHealth,
  catalog,
  selection,
  onSelect,
  theme,
  onToggleTheme,
  auditOpen,
  onToggleAudit,
  onToggleSidebar,
  user,
  onSignOut,
}) {
  const providers = catalog?.providers || [];
  const activeProvider = providers.find((provider) => provider.id === selection.provider);
  const models = activeProvider?.models || [];

  return (
    <header className="z-30 flex h-14 items-center gap-2 border-b border-slate-200 bg-white px-3 dark:border-slate-800 dark:bg-slate-900 sm:gap-4 sm:px-4">
      <button
        type="button"
        className="qf-icon-button lg:hidden"
        onClick={onToggleSidebar}
        aria-label="Open schema explorer"
      >
        <Menu size={18} />
      </button>

      <div className="flex items-center gap-2">
        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
          <Sparkles size={16} />
        </span>
        <div className="leading-tight">
          <div className="text-sm font-semibold text-slate-900 dark:text-white">QueryFlow AI</div>
          <div className="hidden text-[11px] text-slate-500 sm:block">Ask in English · read-only by design</div>
        </div>
      </div>

      <div className="ml-1 hidden min-w-0 items-center gap-1.5 rounded-full border border-slate-200 px-2.5 py-1 dark:border-slate-800 md:flex">
        <Database size={13} className="text-slate-400" aria-hidden="true" />
        <ConnectionIndicator
          health={health}
          loading={healthLoading}
          error={healthError}
          onRetry={onRetryHealth}
        />
      </div>

      <div className="ml-auto flex items-center gap-2">
        <label className="sr-only" htmlFor="provider-select">
          AI provider
        </label>
        <select
          id="provider-select"
          value={selection.provider || ''}
          onChange={(event) => onSelect({ provider: event.target.value, model: '' })}
          className="max-w-[9rem] rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-700 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
        >
          {providers.map((provider) => (
            <option
              key={provider.id}
              value={provider.id}
              disabled={!provider.configured}
              title={provider.configured ? provider.label : 'No API key configured for this provider'}
            >
              {provider.label}
              {provider.configured ? '' : ' (not configured)'}
            </option>
          ))}
        </select>

        <label className="sr-only" htmlFor="model-select">
          Model
        </label>
        <select
          id="model-select"
          value={selection.model || ''}
          onChange={(event) => onSelect({ provider: selection.provider, model: event.target.value })}
          className="hidden max-w-[11rem] rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-700 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200 sm:block"
        >
          {models.map((model) => (
            <option key={model} value={model}>
              {model}
            </option>
          ))}
        </select>

        {user?.username && (
          <span className="hidden max-w-[8rem] truncate text-xs text-slate-600 dark:text-slate-300 sm:inline" title={user.username}>
            {user.username}
          </span>
        )}

        <button
          type="button"
          onClick={onSignOut}
          className="qf-icon-button"
          aria-label="Sign out"
          title="Sign out"
        >
          <LogOut size={18} />
        </button>

        <button
          type="button"
          onClick={onToggleTheme}
          className="qf-icon-button"
          aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          title="Toggle theme"
        >
          {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
        </button>

        <button
          type="button"
          onClick={onToggleAudit}
          className={`qf-icon-button ${auditOpen ? 'bg-indigo-50 text-indigo-600 dark:bg-indigo-500/10 dark:text-indigo-300' : ''}`}
          aria-label="Toggle audit log"
          aria-pressed={auditOpen}
          title="Audit log"
        >
          <History size={18} />
        </button>
      </div>
    </header>
  );
}
