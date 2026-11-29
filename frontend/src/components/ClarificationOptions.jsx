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
            className={`rounded-full border px-3 py-1.5 text-xs font-medium transition ${
              isChosen
                ? 'border-indigo-600 bg-indigo-600 text-white'
                : 'border-slate-300 bg-white text-slate-700 hover:border-indigo-400 hover:text-indigo-700 disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-indigo-500'
            }`}
          >
            {option}
          </button>
        );
      })}
    </div>
  );
}
