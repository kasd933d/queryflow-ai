export default function ClarificationOptions({ message, onChoose }) {
  const options = message.options || [];
  if (options.length === 0) return null;
  const chosen = message.chosen;
  const disabled = Boolean(chosen);

  return (
    <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Clarification options">
      {options.map((option) => {
        const isChosen = chosen === option;
        return (
          <button
            key={option}
            type="button"
            disabled={disabled}
            onClick={() => onChoose(option)}
            aria-pressed={isChosen}
            className="qf-pill disabled:cursor-not-allowed disabled:opacity-45"
            style={
              isChosen
                ? {
                    color: 'var(--qf-primary-text)',
                    background: 'var(--qf-primary-bg)',
                    borderColor: 'var(--qf-primary-bg)',
                  }
                : undefined
            }
          >
            {option}
          </button>
        );
      })}
    </div>
  );
}
