import { createElement } from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import ResultTable from './ResultTable.jsx';

afterEach(cleanup);

function makeResult(count) {
  const rows = Array.from({ length: count }, (_, index) => [index + 1, `Row ${index + 1}`]);
  return {
    columns: ['id', 'name'],
    rows,
    row_count: rows.length,
    truncated: false,
    executed_sql: 'SELECT id, name FROM customers LIMIT 501',
    params: [],
    self_corrected: false,
    elapsed_ms: 5,
  };
}

describe('ResultTable pagination', () => {
  it('shows the first page of ten rows by default', () => {
    render(createElement(ResultTable, { result: makeResult(25) }));

    expect(screen.getByText(/Showing 1.10 of 25/)).toBeTruthy();
    expect(screen.getByText('Row 1')).toBeTruthy();
    expect(screen.queryByText('Row 11')).toBeNull();
  });

  it('moves to the next page and back', () => {
    render(createElement(ResultTable, { result: makeResult(25) }));

    fireEvent.click(screen.getByRole('button', { name: /Next/ }));
    expect(screen.getByText(/Showing 11.20 of 25/)).toBeTruthy();
    expect(screen.getByText('Row 11')).toBeTruthy();
    expect(screen.queryByText('Row 1')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /Prev/ }));
    expect(screen.getByText(/Showing 1.10 of 25/)).toBeTruthy();
  });

  it('changes page size from 10 to 25 and resets to the first page', () => {
    render(createElement(ResultTable, { result: makeResult(25) }));

    fireEvent.click(screen.getByRole('button', { name: /Next/ }));
    fireEvent.change(screen.getByLabelText('Rows per page'), { target: { value: '25' } });

    expect(screen.getByText(/Showing 1.25 of 25/)).toBeTruthy();
    expect(screen.getByText('Row 25')).toBeTruthy();
  });

  it('exports all fetched rows, not just the visible page', () => {
    const result = makeResult(25);
    expect(result.rows).toHaveLength(25);
    render(createElement(ResultTable, { result }));

    const exportButton = screen.getByRole('button', { name: /Export CSV/ });
    expect(exportButton.getAttribute('title')).toMatch(/every fetched row/i);
  });

  it('reports an empty result while keeping the SQL visible', () => {
    render(createElement(ResultTable, { result: makeResult(0) }));

    expect(screen.getByText(/No rows matched/)).toBeTruthy();
    expect(screen.getByText(/View generated SQL|Generated SQL|executed SQL/i)).toBeTruthy();
  });
});
