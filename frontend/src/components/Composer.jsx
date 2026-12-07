import { useEffect, useRef, useState } from 'react';
import { ArrowUp, Loader2 } from 'lucide-react';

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
    <div className="qf-composer">
      <div className="qf-composer-inner">
        <div className="qf-composer-field">
          <label htmlFor="composer" className="qf-sr-only">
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
            className="qf-textarea"
          />
          <span className="qf-counter">
            {text.length}/{LIMIT}
          </span>
        </div>
        <button
          type="button"
          onClick={submit}
          disabled={disabled || !text.trim()}
          className="qf-send"
          aria-label="Send message"
        >
          {disabled ? <Loader2 size={16} className="qf-spin" /> : <ArrowUp size={17} />}
        </button>
      </div>
      <p className="qf-composer-hint">
        Enter to send · Shift+Enter for a new line · reads are never allowed to change data.
      </p>
    </div>
  );
}
