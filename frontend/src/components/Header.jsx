import { Database, History, LogOut, Menu, Moon, RefreshCw, Sun } from 'lucide-react';

function Disconnected({ onRetry }) {
  return (
    <span className="inline-flex items-center gap-2" style={{ color: 'var(--qf-danger)' }}>
      <span className="qf-dot qf-dot--danger" aria-hidden="true" />
      <span>Disconnected</span>
      <button
        type="button"
        onClick={onRetry}
        className="inline-flex items-center gap-1 underline underline-offset-2"
      >
        <RefreshCw size={11} /> Retry
      </button>
    </span>
  );
}

function ConnectionIndicator({ health, loading, error, onRetry }) {
  if (error) return <Disconnected onRetry={onRetry} />;

  if (loading && !health) {
    return (
      <span className="inline-flex items-center gap-2">
        <span className="qf-dot qf-skeleton" aria-hidden="true" />
        <span>Checking MySQL…</span>
      </span>
    );
  }

  if (health && health.database && health.database.connected) {
    const { name, latency_ms: latency } = health.database;
    return (
      <span className="inline-flex min-w-0 items-center gap-2">
        <span className="qf-dot qf-dot--ok" aria-hidden="true" />
        <span className="truncate">
          MySQL · {name}
          {latency !== null && latency !== undefined ? ` · ${Math.round(latency)} ms` : ''}
        </span>
      </span>
    );
  }

  if (health && health.status === 'degraded') {
    return (
      <span className="inline-flex items-center gap-2" style={{ color: 'var(--qf-warn)' }}>
        <span className="qf-dot qf-dot--warn" aria-hidden="true" />
        <span>Degraded</span>
      </span>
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
    <header className="qf-header">
      <button
        type="button"
        className="qf-icon-btn lg:hidden"
        onClick={onToggleSidebar}
        aria-label="Open schema explorer"
      >
        <Menu size={18} />
      </button>

      <div className="qf-brand">
        <span className="qf-brand-mark" aria-hidden="true">
          Q
        </span>
        <div className="min-w-0 leading-tight">
          <div className="qf-brand-name">
            QueryFlow<span>AI</span>
          </div>
          <div className="qf-brand-tag">Ask in English · read-only by design</div>
        </div>
      </div>

      <div className="qf-status">
        <Database size={11} aria-hidden="true" />
        <ConnectionIndicator
          health={health}
          healthLoading={healthLoading}
          error={healthError}
          onRetry={onRetryHealth}
        />
      </div>

      <div className="qf-header-actions">
        <label className="qf-sr-only" htmlFor="provider-select">
          AI provider
        </label>
        <select
          id="provider-select"
          value={selection.provider || ''}
          onChange={(event) => onSelect({ provider: event.target.value, model: '' })}
          className="qf-select w-[8.5rem] min-w-0 sm:w-[8.5rem]"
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

        <label className="qf-sr-only" htmlFor="model-select">
          Model
        </label>
        <select
          id="model-select"
          value={selection.model || ''}
          onChange={(event) => onSelect({ provider: selection.provider, model: event.target.value })}
          className="qf-select hidden w-[10.5rem] sm:block"
        >
          {models.map((model) => (
            <option key={model} value={model}>
              {model}
            </option>
          ))}
        </select>

        {user?.username && (
          <span
            className="qf-mono hidden max-w-[9rem] truncate text-[11px] md:inline"
            style={{ color: 'var(--qf-muted)' }}
            title={user.username}
          >
            {user.username}
          </span>
        )}

        <button
          type="button"
          onClick={onToggleTheme}
          className="qf-icon-btn"
          aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          title="Toggle theme"
        >
          {theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
        </button>

        <button
          type="button"
          onClick={onToggleAudit}
          className="qf-icon-btn"
          aria-label="Toggle audit log"
          aria-pressed={auditOpen}
          title="Audit log"
        >
          <History size={17} />
        </button>

        <button
          type="button"
          onClick={onSignOut}
          className="qf-icon-btn"
          aria-label="Sign out"
          title="Sign out"
        >
          <LogOut size={17} />
        </button>
      </div>
    </header>
  );
}
