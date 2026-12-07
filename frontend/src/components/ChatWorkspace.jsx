import { useEffect, useRef } from 'react';
import { AlertTriangle, ArrowUpRight, Clock, RotateCcw, Sparkles, User } from 'lucide-react';
import { IntentBadge } from './Badges.jsx';
import ClarificationOptions from './ClarificationOptions.jsx';
import InsertPreviewCard from './InsertPreviewCard.jsx';
import ResultTable from './ResultTable.jsx';
import Composer from './Composer.jsx';
import { READ_PROMPTS } from './SamplePrompts.jsx';

function LoadingMessage() {
  return (
    <div className="w-full" role="status" aria-live="polite">
      <div className="qf-meta">
        <span className="qf-stamp inline-flex items-center gap-1.5">
          <Sparkles size={11} className="qf-spin" />
          Working
        </span>
      </div>
      <div className="qf-skeleton h-2.5 w-2/3" aria-hidden="true" />
      <div className="qf-skeleton mt-2 h-2.5 w-1/3" aria-hidden="true" />
    </div>
  );
}

function EmptyState({ onSelect }) {
  return (
    <div className="qf-empty">
      <p className="qf-eyebrow">The demo dataset · customers, products, orders</p>
      <h2 className="qf-empty-title mt-3">
        Ask a question.
        <br />
        Read the <em>answer</em>, not the query.
      </h2>
      <p className="qf-empty-lead">
        QueryFlow writes the SQL, runs it read-only, and shows you the rows. Inserts arrive as a
        reviewable card — nothing is written until you confirm.
      </p>
      <div className="qf-suggestions">
        {READ_PROMPTS.slice(0, 3).map((prompt) => (
          <button key={prompt} type="button" onClick={() => onSelect(prompt)} className="qf-pill">
            {prompt}
            <ArrowUpRight size={12} className="ml-1.5 inline align-[-1px] opacity-60" />
          </button>
        ))}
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
      <div className="qf-limit-card w-full max-w-2xl">
        <div className="flex items-start gap-2.5">
          <Clock size={15} className="mt-0.5 shrink-0" />
          <div className="min-w-0 flex-1">
            <p>{message.content}</p>
            <p className="mt-1 text-[11.5px] opacity-75">
              Limits reset at 00:00 UTC. You can still read the schema and your history.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (message.type === 'error') {
    return (
      <div className="qf-error-card w-full max-w-2xl">
        <div className="flex items-start gap-2.5">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" />
          <div className="min-w-0 flex-1">
            <p>{message.content}</p>
            {message.errorCode && (
              <p className="qf-mono mt-1 text-[10.5px] uppercase tracking-wider opacity-70">
                {message.errorCode}
              </p>
            )}
            {message.retryable && (
              <button
                type="button"
                onClick={onRetry}
                className="qf-btn qf-btn--sm mt-2.5 border-current bg-transparent"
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
    <div className="w-full">
      <div className="qf-meta">
        <IntentBadge intent={message.intent} />
        {typeof message.elapsedMs === 'number' && (
          <span className="qf-stamp">{message.elapsedMs} ms</span>
        )}
      </div>

      <p className="qf-answer">{message.content}</p>

      {message.type === 'clarification' && (
        <>
          {message.clarificationQuestion && !message.content.includes(message.clarificationQuestion) && (
            <p className="mt-2 text-sm font-medium">{message.clarificationQuestion}</p>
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
    if (!endRef.current) return;
    const reduced =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    endRef.current.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'end' });
  }, [messages]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="qf-thread" aria-live="polite" aria-relevant="additions text">
        {messages.length === 0 ? (
          <EmptyState onSelect={send} />
        ) : (
          <ul className="qf-thread-inner qf-list">
            {messages.map((message) =>
              message.role === 'user' ? (
                <li key={message.id} className="qf-turn qf-turn--user">
                  <div className="qf-bubble">{message.content}</div>
                  <span className="qf-avatar" aria-hidden="true">
                    <User size={12} />
                  </span>
                </li>
              ) : (
                <li key={message.id} className="qf-turn">
                  <span className="qf-avatar" aria-hidden="true">
                    <span className="qf-mono text-[10px]">Q</span>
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
        <div
          className="border-t px-4 py-2 text-[11.5px]"
          style={{
            borderColor: 'color-mix(in srgb, var(--qf-warn) 30%, transparent)',
            background: 'var(--qf-warn-wash)',
            color: 'var(--qf-warn)',
          }}
        >
          <p className="mx-auto max-w-3xl">
            No AI provider is configured, so questions will fail. Set a{' '}
            <code className="qf-mono">GEMINI_API_KEY</code>,{' '}
            <code className="qf-mono">OPENAI_API_KEY</code> or{' '}
            <code className="qf-mono">GROQ_API_KEY</code> in the <code className="qf-mono">.env</code>{' '}
            file at the project root, then restart the backend.
          </p>
        </div>
      )}

      <Composer onSend={send} disabled={isSending} />
    </div>
  );
}
