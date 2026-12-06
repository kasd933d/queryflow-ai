import { useCallback, useEffect, useState } from 'react';
import { X } from 'lucide-react';
import Header from './components/Header.jsx';
import SchemaExplorer from './components/SchemaExplorer.jsx';
import SamplePrompts from './components/SamplePrompts.jsx';
import ChatWorkspace from './components/ChatWorkspace.jsx';
import AuditPanel from './components/AuditPanel.jsx';
import LoginScreen from './components/LoginScreen.jsx';
import { useAuth } from './hooks/useAuth.js';
import { useTheme } from './hooks/useTheme.js';
import { useHealth } from './hooks/useHealth.js';
import { useModels } from './hooks/useModels.js';
import { useSchema } from './hooks/useSchema.js';
import { useLogs } from './hooks/useLogs.js';
import { useChat } from './hooks/useChat.js';

function Workspace({ user, onSignOut }) {
  const { theme, toggle } = useTheme();
  const health = useHealth();
  const models = useModels();
  const schema = useSchema();
  const logs = useLogs();
  const [auditOpen, setAuditOpen] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const refreshData = useCallback(() => {
    schema.refresh(true);
    logs.refresh();
  }, [schema.refresh, logs.refresh]);

  const chat = useChat({
    provider: models.selection.provider,
    model: models.selection.model,
    onActivity: logs.refresh,
  });

  const send = useCallback(
    (text) => {
      setSidebarOpen(false);
      chat.send(text);
    },
    [chat.send],
  );

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        setSidebarOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  return (
    <div className="flex h-screen flex-col overflow-hidden">
      <Header
        health={health.health}
        healthLoading={health.loading}
        healthError={health.error}
        onRetryHealth={health.refresh}
        catalog={models.catalog}
        selection={models.selection}
        onSelect={models.setSelection}
        theme={theme}
        onToggleTheme={toggle}
        auditOpen={auditOpen}
        onToggleAudit={() => setAuditOpen((value) => !value)}
        onToggleSidebar={() => setSidebarOpen(true)}
        user={user}
        onSignOut={onSignOut}
      />

      <div className="flex min-h-0 flex-1">
        {sidebarOpen && (
          <div
            className="fixed inset-0 z-30 bg-slate-900/40 lg:hidden"
            onClick={() => setSidebarOpen(false)}
            aria-hidden="true"
          />
        )}

        <aside
          className={`${
            sidebarOpen ? 'fixed inset-y-14 left-0 z-40 flex w-[300px]' : 'hidden'
          } min-h-0 flex-col border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 lg:static lg:z-auto lg:flex lg:w-[300px] lg:shrink-0`}
          aria-label="Schema explorer and sample prompts"
        >
          <div className="flex items-center justify-between px-4 pt-3 lg:hidden">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Explore</span>
            <button
              type="button"
              onClick={() => setSidebarOpen(false)}
              className="qf-icon-button h-8 w-8"
              aria-label="Close schema explorer"
            >
              <X size={16} />
            </button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            <SchemaExplorer
              schema={schema.schema}
              loading={schema.loading}
              error={schema.error}
              onRefresh={schema.refresh}
            />
            <SamplePrompts onSelect={send} />
          </div>
        </aside>

        <main className="flex min-h-0 min-w-0 flex-1 flex-col">
          <ChatWorkspace
            messages={chat.messages}
            isSending={chat.isSending}
            send={send}
            retryLast={chat.retryLast}
            chooseOption={chat.chooseOption}
            onRefreshData={refreshData}
            noProviderConfigured={Boolean(
              models.catalog && !models.catalog.providers.some((provider) => provider.configured),
            )}
          />
        </main>

        {auditOpen && (
          <aside
            className="fixed inset-x-0 bottom-0 z-40 max-h-[70vh] rounded-t-2xl border-t border-slate-200 shadow-2xl dark:border-slate-800 lg:static lg:inset-auto lg:z-auto lg:max-h-none lg:w-[340px] lg:shrink-0 lg:rounded-none lg:border-l lg:border-t-0 lg:shadow-none"
            aria-label="Audit log"
          >
            <AuditPanel
              items={logs.items}
              total={logs.total}
              loading={logs.loading}
              error={logs.error}
              onRefresh={logs.refresh}
              onLoadMore={logs.loadMore}
              hasMore={logs.hasMore}
              onClose={() => setAuditOpen(false)}
            />
          </aside>
        )}
      </div>
    </div>
  );
}

export default function App() {
  const auth = useAuth();

  if (!auth.session) return <LoginScreen onLogin={auth.login} onRegister={auth.register} />;

  return <Workspace user={auth.session.user} onSignOut={auth.logout} />;
}
