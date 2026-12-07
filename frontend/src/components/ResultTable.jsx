import { useState } from 'react';
import { ChevronLeft, ChevronRight, Download, ShieldCheck, Sparkles, TriangleAlert } from 'lucide-react';
import SqlBlock from './SqlBlock.jsx';
import { downloadCsv } from '../utils/csv.js';

const PAGE_SIZES = [10, 25, 50];

function Cell({ value }) {
  if (value === null || value === undefined) {
    return <span className="qf-null">NULL</span>;
  }
  if (typeof value === 'number') {
    return <span className="tabular-nums">{value}</span>;
  }
  const text = String(value);
  return (
    <span className="block max-w-[22rem] truncate" title={text}>
      {text}
    </span>
  );
}

export default function ResultTable({ result }) {
  const [pageSize, setPageSize] = useState(10);
  const [page, setPage] = useState(0);

  const rows = result.rows || [];
  const columns = result.columns || [];
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const safePage = Math.min(page, pageCount - 1);
  const start = safePage * pageSize;
  const visible = rows.slice(start, start + pageSize);

  return (
    <div className="mt-3.5">
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <span className="qf-chip qf-chip--read">
          <ShieldCheck size={10} /> Read-only
        </span>
        {result.self_corrected && (
          <span className="qf-chip qf-chip--read">
            <Sparkles size={10} /> Auto-corrected
          </span>
        )}
        {result.truncated && (
          <span className="qf-chip qf-chip--warn">
            <TriangleAlert size={10} /> Truncated at 500 rows
          </span>
        )}
        <span className="qf-stamp ml-auto">
          {result.row_count} rows · {result.elapsed_ms} ms
        </span>
      </div>

      {rows.length === 0 ? (
        <p
          className="rounded-[10px] border border-dashed px-3 py-5 text-center text-[12.5px]"
          style={{ borderColor: 'var(--qf-line)', color: 'var(--qf-muted)' }}
        >
          No rows matched. The SQL is still available below.
        </p>
      ) : (
        <>
          <div className="qf-table-wrap">
            <table className="qf-table">
              <thead>
                <tr>
                  {columns.map((column, index) => (
                    <th key={`${column}-${index}`} scope="col">
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visible.map((row, rowIndex) => (
                  <tr key={`${safePage}-${rowIndex}`}>
                    {row.map((value, columnIndex) => (
                      <td
                        key={columnIndex}
                        className={typeof value === 'number' ? 'text-right' : undefined}
                      >
                        <Cell value={value} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            <span className="qf-stamp">
              Showing {start + 1}–{Math.min(start + pageSize, rows.length)} of {rows.length}
            </span>
            <label className="ml-auto flex items-center gap-1.5">
              <span className="qf-sr-only">Rows per page</span>
              <select
                value={pageSize}
                onChange={(event) => {
                  setPageSize(Number(event.target.value));
                  setPage(0);
                }}
                className="qf-select h-[30px] min-h-0 w-[6.5rem] py-0 text-[11px]"
              >
                {PAGE_SIZES.map((size) => (
                  <option key={size} value={size}>
                    {size} / page
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="qf-btn qf-btn--sm"
              onClick={() => setPage((current) => Math.max(0, current - 1))}
              disabled={safePage === 0}
            >
              <ChevronLeft size={13} /> Prev
            </button>
            <button
              type="button"
              className="qf-btn qf-btn--sm"
              onClick={() => setPage((current) => Math.min(pageCount - 1, current + 1))}
              disabled={safePage >= pageCount - 1}
            >
              Next <ChevronRight size={13} />
            </button>
            <button
              type="button"
              className="qf-btn qf-btn--sm"
              onClick={() => downloadCsv(columns, rows)}
              title="Export every fetched row"
            >
              <Download size={13} /> Export CSV
            </button>
          </div>
        </>
      )}

      <SqlBlock sql={result.executed_sql} params={result.params} />
    </div>
  );
}
