import { useEffect, useRef } from 'react';
import { AlertTriangle, Clock, MessageSquare, RotateCcw, Sparkles, User } from 'lucide-react';
import { IntentBadge } from './Badges.jsx';
import ClarificationOptions from './ClarificationOptions.jsx';
import InsertPreviewCard from './InsertPreviewCard.jsx';
import ResultTable from './ResultTable.jsx';
import Composer from './Composer.jsx';
import { READ_PROMPTS } from './SamplePrompts.jsx';

function LoadingMessage() {
  return (
    <div className="qf-card w-full max-w-2xl p-4" role="status" aria-live="polite">
      <div className="flex items-center gap-2 text-xs font-medium text-slate-500">
        <Sparkles size={14} className="animate-pulse text-indigo-500" />
        Understanding your request…
      </div>
      <div className="qf-skeleton mt-3 space-y-2" aria-hidden="true">
        <div className="h-2.5 w-3/4 rounded bg-slate-200 dark:bg-slate-700" />
        <div className="h-2.5 w-1/2 rounded bg-slate-200 dark:bg-slate-700" />
      </div>
    </div>
  );
}

function EmptyState({ onSelect }) {
  return (
    <div className="mx-auto mt-8 max-w-2xl">
      <div className="qf-card p-5">
        <div className="flex items-center gap-2">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <Sparkles size={18} />
          </span>
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-white">
              Ask about your data in plain English
            </h2>
            <p className="text-xs text-slate-500">
              QueryFlow writes the SQL, guards it, and only inserts after you confirm.
            </p>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          {READ_PROMPTS.slice(0, 3).map((prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => onSelect(prompt)}
              className="rounded-full border border-slate-300 px-3 py-1.5 text-xs text-slate-700 transition hover:border-indigo-400 hover:text-indigo-700 dark:border-slate-700 dark:text-slate-200 dark:hover:border-indigo-500"
            >
              {prompt}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

// A spent daily budget is not a failure: it resets on its own, so it gets a
// calmer card than an error and no Retry button.
const LIMIT_CODES = new Set(['DAILY_LIMIT_REACHED', 'GLOBAL_LIMIT_REACHED']);

function AssistantMessage({ message, onChoose, onRetry, onRefreshData }) {
  if (message.type === 'loading') return <LoadingMessage />;

  if (message.type === 'error' && LIMIT_CODES.has(message.errorCode)) {
    return (
      <div className="qf-card w-full max-w-2xl border-amber-200 p-4 dark:border-amber-500/40">
        <div className="flex items-start gap-2 text-sm text-amber-800 dark:text-amber-200">
          <Clock size={16} className="mt-0.5 shrink-0" />
          <div className="min-w-0 flex-1">
            <p>{message.content}</p>
            <p className="mt-1 text-[11px] text-amber-700/80 dark:text-amber-300/70">
              Limits reset at 00:00 UTC. You can still read the schema and your history.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (message.type === 'error') {
    return (
      <div className="qf-card w-full max-w-2xl border-rose-200 p-4 dark:border-rose-500/40">
        <div className="flex items-start gap-2 text-sm text-rose-700 dark:text-rose-300">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" />
          <div className="min-w-0 flex-1">
            <p>{message.content}</p>
            {message.errorCode && (
              <p className="mt-1 font-mono text-[11px] text-rose-500">{message.errorCode}</p>
            )}
            {message.retryable && (
              <button
                type="button"
                onClick={onRetry}
                className="mt-2 inline-flex items-center gap-1 rounded-lg border border-rose-300 px-2 py-1 text-xs font-medium hover:bg-rose-50 dark:border-rose-500/40 dark:hover:bg-rose-500/10"
              >
                <RotateCcw size={12} /> Retry
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="qf-card w-full max-w-2xl p-4">
      <div className="flex flex-wrap items-center gap-2">
        <IntentBadge intent={message.intent} />
        {typeof message.elapsedMs === 'number' && (
          <span className="text-[11px] text-slate-400">{message.elapsedMs} ms</span>
        )}
      </div>

      <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-700 dark:text-slate-200">
        {message.content}
      </p>

      {message.type === 'clarification' && (
        <>
          {message.clarificationQuestion && !message.content.includes(message.clarificationQuestion) && (
            <p className="mt-2 text-sm font-medium text-slate-800 dark:text-slate-100">
              {message.clarificationQuestion}
            </p>
          )}
          <ClarificationOptions message={message} onChoose={(option) => onChoose(message, option)} />
        </>
      )}

      {message.type === 'result' && <ResultTable result={message.result} />}

      {message.type === 'preview' && (
        <InsertPreviewCard preview={message.preview} onRefresh={onRefreshData} onAskAgain={onRetry} />
      )}
    </div>
  );
}

export default function ChatWorkspace({
  messages,
  isSending,
  send,
  retryLast,
  chooseOption,
  onRefreshData,
  noProviderConfigured = false,
}) {
  const endRef = useRef(null);

  useEffect(() => {
    if (endRef.current) endRef.current.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div
        className="min-h-0 flex-1 overflow-y-auto px-3 py-4 sm:px-6"
        aria-live="polite"
        aria-relevant="additions text"
      >
        {messages.length === 0 ? (
          <EmptyState onSelect={send} />
        ) : (
          <ul className="mx-auto flex max-w-3xl flex-col gap-4">
            {messages.map((message) =>
              message.role === 'user' ? (
                <li key={message.id} className="flex justify-end">
                  <div className="flex max-w-[85%] items-start gap-2">
                    <div className="whitespace-pre-wrap rounded-2xl rounded-br-sm bg-indigo-600 px-4 py-2.5 text-sm text-white">
                      {message.content}
                    </div>
                    <span className="mt-0.5 hidden h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-200 text-slate-600 dark:bg-slate-700 dark:text-slate-200 sm:flex">
                      <User size={14} />
                    </span>
                  </div>
                </li>
              ) : (
                <li key={message.id} className="flex items-start gap-2">
                  <span className="mt-0.5 hidden h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-100 text-indigo-600 dark:bg-indigo-500/15 dark:text-indigo-300 sm:flex">
                    <MessageSquare size={14} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <AssistantMessage
                      message={message}
                      onChoose={chooseOption}
                      onRetry={retryLast}
                      onRefreshData={onRefreshData}
                    />
                  </div>
                </li>
              ),
            )}
          </ul>
        )}
        <div ref={endRef} />
      </div>

      {noProviderConfigured && (
        <div className="border-t border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200 sm:px-4">
          <p className="mx-auto max-w-3xl">
            No AI provider is configured, so questions will fail. Set a{' '}
            <code className="font-mono">GEMINI_API_KEY</code>,{' '}
            <code className="font-mono">OPENAI_API_KEY</code> or{' '}
            <code className="font-mono">GROQ_API_KEY</code> in the{' '}
            <code className="font-mono">.env</code> file at the project root, then restart
            the backend.
          </p>
        </div>
      )}

      <Composer onSend={send} disabled={isSending} />
    </div>
  );
}
