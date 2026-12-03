import { describe, expect, it, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import InsertPreviewCard from './InsertPreviewCard.jsx';
import { api } from '../api/client';

vi.mock('../api/client', () => ({
  api: { executeInsert: vi.fn(), cancelInsert: vi.fn() },
}));

const PREVIEW = {
  preview_id: 'signed-token-value',
  target_table: 'customers',
  fields: [
    {
      column: 'name',
      label: 'Name',
      sql_type: 'VARCHAR(120)',
      value: 'Zainab Khan',
      required: true,
      read_only: false,
    },
    {
      column: 'email',
      label: 'Email',
      sql_type: 'VARCHAR(150)',
      value: 'zainab@example.com',
      required: true,
      read_only: false,
    },
  ],
  missing_required_fields: [],
  sql_preview: 'INSERT INTO `customers` (`name`, `email`) VALUES (%s, %s)',
  expires_at: '2030-01-01T00:00:00+00:00',
};

const networkError = () =>
  Object.assign(new Error('Could not reach the QueryFlow AI server.'), {
    status: 0,
    code: 'NETWORK_ERROR',
    fields: {},
  });

const success = { status: 'SUCCESS', inserted_id: 5, record: { id: 5 } };

function confirmButton() {
  return screen.getByRole('button', { name: /confirm & insert/i });
}

describe('InsertPreviewCard idempotency key', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('reuses the same key when a failed confirmation is retried', async () => {
    api.executeInsert.mockRejectedValueOnce(networkError()).mockResolvedValueOnce(success);

    render(<InsertPreviewCard preview={PREVIEW} />);

    fireEvent.click(confirmButton());
    expect(await screen.findByText(/could not reach the queryflow ai server/i)).toBeInTheDocument();

    fireEvent.click(confirmButton());
    expect(await screen.findByText(/inserted into customers/i)).toBeInTheDocument();

    expect(api.executeInsert).toHaveBeenCalledTimes(2);
    const [first, retry] = api.executeInsert.mock.calls;
    expect(retry[0].idempotency_key).toBe(first[0].idempotency_key);
    expect(retry[0].values).toEqual(first[0].values);
  });

  it('reuses the same key after the card remounts for the same preview', async () => {
    api.executeInsert.mockResolvedValue(success);

    const { unmount } = render(<InsertPreviewCard preview={PREVIEW} />);
    fireEvent.click(confirmButton());
    await screen.findByText(/inserted into customers/i);
    const firstKey = api.executeInsert.mock.calls[0][0].idempotency_key;

    // A remount (re-render of the transcript, error boundary, hot reload) must
    // not turn a retried confirmation into a second insert.
    unmount();
    render(<InsertPreviewCard preview={{ ...PREVIEW }} />);
    fireEvent.click(confirmButton());
    await screen.findByText(/inserted into customers/i);
    const retriedKey = api.executeInsert.mock.calls[1][0].idempotency_key;

    expect(firstKey).toBeTruthy();
    expect(retriedKey).toBe(firstKey);
  });

  it('uses a different key for a different preview', async () => {
    api.executeInsert.mockResolvedValue(success);

    const { unmount } = render(<InsertPreviewCard preview={PREVIEW} />);
    fireEvent.click(confirmButton());
    await screen.findByText(/inserted into customers/i);
    const firstKey = api.executeInsert.mock.calls[0][0].idempotency_key;

    unmount();
    render(<InsertPreviewCard preview={{ ...PREVIEW, preview_id: 'another-signed-token' }} />);
    fireEvent.click(confirmButton());
    await screen.findByText(/inserted into customers/i);
    const secondKey = api.executeInsert.mock.calls[1][0].idempotency_key;

    expect(secondKey).not.toBe(firstKey);
  });
});
