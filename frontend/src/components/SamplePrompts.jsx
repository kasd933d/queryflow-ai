const READ_PROMPTS = [
  'Show all customers from Karachi',
  'What are the top 5 products by revenue?',
  'How many orders are pending?',
  "Show last month's best customer",
];

const INSERT_PROMPTS = [
  'Add a new customer named Sara Ahmed from Karachi, email sara@test.com',
  'Add a product Webcam HD in Electronics priced 59.99 with 40 in stock',
  'Create an order for ali.khan@example.com: 2 Wireless Mouse',
  'Add a customer named Omar',
];

function PromptGroup({ title, prompts, onSelect }) {
  return (
    <div>
      <h3 className="px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{title}</h3>
      <ul className="mt-1.5 space-y-1">
        {prompts.map((prompt) => (
          <li key={prompt}>
            <button
              type="button"
              onClick={() => onSelect(prompt)}
              className="w-full rounded-lg px-2 py-1.5 text-left text-xs leading-snug text-slate-600 transition hover:bg-indigo-50 hover:text-indigo-700 dark:text-slate-300 dark:hover:bg-indigo-500/10 dark:hover:text-indigo-300"
            >
              {prompt}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function SamplePrompts({ onSelect }) {
  return (
    <div className="space-y-4 border-t border-slate-200 px-3 py-4 dark:border-slate-800">
      <PromptGroup title="Read" prompts={READ_PROMPTS} onSelect={onSelect} />
      <PromptGroup title="Insert (needs confirmation)" prompts={INSERT_PROMPTS} onSelect={onSelect} />
    </div>
  );
}

export { READ_PROMPTS };
