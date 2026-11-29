import { useEffect, useRef, useState } from 'react';
import { Loader2, Send } from 'lucide-react';

const LIMIT = 2000;

export default function Composer({ onSend, disabled }) {
  const [text, setText] = useState('');
  const textareaRef = useRef(null);

  useEffect(() => {
    const node = textareaRef.current;
    if (!node) return;
    node.style.height = 'auto';
    node.style.height = `${Math.min(node.scrollHeight, 160)}px`;
  }, [text]);

  const submit = () => {
    const value = text.trim();
    if (!value || disabled) return;
    onSend(value);
    setText('');
  };

  return (
    <div className="border-t border-slate-200 bg-white px-3 py-3 dark:border-slate-800 dark:bg-slate-900 sm:px-4">
      <div className="mx-auto flex max-w-3xl items-end gap-2">
        <div className="relative flex-1">
          <label htmlFor="composer" className="sr-only">
            Ask a question about your data
          </label>
          <textarea
            id="composer"
            ref={textareaRef}
            rows={1}
            value={text}
            maxLength={LIMIT}
            disabled={disabled}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault();
                submit();
              }
            }}
            placeholder="Ask about customers, products or orders…"
            className="qf-input max-h-40 resize-none pr-16"
          />
          <span className="pointer-events-none absolute bottom-2 right-3 text-[10px] text-slate-400">
            {text.length}/{LIMIT}
          </span>
        </div>
        <button
          type="button"
          onClick={submit}
          disabled={disabled || !text.trim()}
          className="qf-button-primary h-10 w-10 shrink-0 p-0"
          aria-label="Send message"
        >
          {disabled ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}
        </button>
      </div>
      <p className="mx-auto mt-1.5 max-w-3xl text-[11px] text-slate-400">
        Enter to send · Shift+Enter for a new line · reads are never allowed to change data.
      </p>
    </div>
  );
}
