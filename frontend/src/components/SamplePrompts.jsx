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
      <h3 className="qf-eyebrow px-2">{title}</h3>
      <ul className="mt-1.5 space-y-0.5">
        {prompts.map((prompt) => (
          <li key={prompt}>
            <button
              type="button"
              onClick={() => onSelect(prompt)}
              className="w-full rounded-md px-2 py-1.5 text-left text-[12px] leading-snug transition-colors duration-150 hover:bg-[color:var(--qf-accent-wash)] hover:text-[color:var(--qf-accent)]"
              style={{ color: 'var(--qf-muted)' }}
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
    <div
      className="space-y-4 px-2 py-4"
      style={{ borderTop: '1px solid var(--qf-line-soft)' }}
    >
      <PromptGroup title="Read" prompts={READ_PROMPTS} onSelect={onSelect} />
      <PromptGroup title="Insert · needs confirmation" prompts={INSERT_PROMPTS} onSelect={onSelect} />
    </div>
  );
}

export { READ_PROMPTS };
