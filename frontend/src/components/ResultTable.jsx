import { useState } from 'react';
import { ChevronLeft, ChevronRight, Download, ShieldCheck, Sparkles, TriangleAlert } from 'lucide-react';
import SqlBlock from './SqlBlock.jsx';
import { downloadCsv } from '../utils/csv.js';

const PAGE_SIZES = [10, 25, 50];

function Cell({ value }) {
  if (value === null || value === undefined) {
    return <span className="italic text-slate-400">NULL</span>;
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
    <div className="mt-3">
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300">
          <ShieldCheck size={12} /> Read-only
        </span>
        {result.self_corrected && (
          <span className="inline-flex items-center gap-1 rounded-full bg-violet-50 px-2 py-0.5 text-[11px] font-medium text-violet-700 dark:bg-violet-500/10 dark:text-violet-300">
            <Sparkles size={12} /> Auto-corrected
          </span>
        )}
        {result.truncated && (
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-700 dark:bg-amber-500/10 dark:text-amber-300">
            <TriangleAlert size={12} /> Truncated at 500 rows
          </span>
        )}
        <span className="ml-auto text-[11px] text-slate-500">{result.row_count} rows · {result.elapsed_ms} ms</span>
      </div>

      {rows.length === 0 ? (
        <p className="rounded-lg border border-dashed border-slate-300 px-3 py-4 text-center text-xs text-slate-500 dark:border-slate-700">
          No rows matched. The SQL is still available below.
        </p>
      ) : (
        <>
          <div className="max-h-80 overflow-auto rounded-lg border border-slate-200 dark:border-slate-800">
            <table className="min-w-full border-collapse text-left text-xs">
              <thead className="sticky top-0 z-10 bg-slate-100 dark:bg-slate-800">
                <tr>
                  {columns.map((column, index) => (
                    <th
                      key={`${column}-${index}`}
                      scope="col"
                      className="whitespace-nowrap px-3 py-2 font-semibold text-slate-700 dark:text-slate-200"
                    >
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visible.map((row, rowIndex) => (
                  <tr
                    key={`${safePage}-${rowIndex}`}
                    className={
                      (start + rowIndex) % 2 === 0
                        ? 'bg-white dark:bg-slate-900'
                        : 'bg-slate-50 dark:bg-slate-900/60'
                    }
                  >
                    {row.map((value, columnIndex) => (
                      <td
                        key={columnIndex}
                        className={`whitespace-nowrap px-3 py-1.5 text-slate-700 dark:text-slate-300 ${
                          typeof value === 'number' ? 'text-right' : ''
                        }`}
                      >
                        <Cell value={value} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
            <span>
              Showing {start + 1}–{Math.min(start + pageSize, rows.length)} of {rows.length}
            </span>
            <label className="ml-auto flex items-center gap-1">
              <span className="sr-only">Rows per page</span>
              <select
                value={pageSize}
                onChange={(event) => {
                  setPageSize(Number(event.target.value));
                  setPage(0);
                }}
                className="rounded border border-slate-300 bg-white px-1.5 py-1 text-xs dark:border-slate-700 dark:bg-slate-950"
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
              className="qf-button-secondary px-2 py-1 text-xs"
              onClick={() => setPage((current) => Math.max(0, current - 1))}
              disabled={safePage === 0}
            >
              <ChevronLeft size={14} /> Prev
            </button>
            <button
              type="button"
              className="qf-button-secondary px-2 py-1 text-xs"
              onClick={() => setPage((current) => Math.min(pageCount - 1, current + 1))}
              disabled={safePage >= pageCount - 1}
            >
              Next <ChevronRight size={14} />
            </button>
            <button
              type="button"
              className="qf-button-secondary px-2 py-1 text-xs"
              onClick={() => downloadCsv(columns, rows)}
              title="Export every fetched row"
            >
              <Download size={14} /> Export CSV
            </button>
          </div>
        </>
      )}

      <SqlBlock sql={result.executed_sql} params={result.params} />
    </div>
  );
}
