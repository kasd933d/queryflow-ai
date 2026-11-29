import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Database,
  KeyRound,
  Link2,
  RefreshCw,
  Search,
  Table2,
} from 'lucide-react';

function ColumnRow({ column }) {
  const isPrimary = column.key === 'PRI';
  const isUnique = column.key === 'UNI';
  const isForeign = Boolean(column.references);

  return (
    <li className="flex flex-wrap items-center gap-x-2 gap-y-1 py-1 text-xs">
      <span className="font-mono text-slate-700 dark:text-slate-200">{column.name}</span>
      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] uppercase text-slate-500 dark:bg-slate-800 dark:text-slate-400">
        {column.column_type}
      </span>
      {isPrimary && (
        <span title="Primary key" aria-label="Primary key">
          <KeyRound size={12} className="text-amber-500" />
        </span>
      )}
      {isUnique && (
        <span title="Unique" aria-label="Unique">
          <KeyRound size={12} className="text-sky-500" />
        </span>
      )}
      {isForeign && (
        <span
          title={`Foreign key → ${column.references}`}
          aria-label={`Foreign key to ${column.references}`}
        >
          <Link2 size={12} className="text-violet-500" />
        </span>
      )}
      {!column.is_nullable && (
        <span className="rounded bg-slate-100 px-1 py-0.5 text-[10px] font-medium text-slate-500 dark:bg-slate-800 dark:text-slate-400">
          NOT NULL
        </span>
      )}
    </li>
  );
}

export default function SchemaExplorer({ schema, loading, error, onRefresh }) {
  const [filter, setFilter] = useState('');
  const [openTables, setOpenTables] = useState({ customers: true, products: true, orders: true });

  const tables = useMemo(() => {
    const list = schema?.tables || [];
    const needle = filter.trim().toLowerCase();
    if (!needle) return list;
    return list
      .map((table) => ({
        ...table,
        columns: table.columns.filter(
          (column) =>
            column.name.toLowerCase().includes(needle) || table.name.toLowerCase().includes(needle),
        ),
      }))
      .filter(
        (table) => table.columns.length > 0 || table.name.toLowerCase().includes(needle),
      );
  }, [schema, filter]);

  const toggle = (name) => setOpenTables((current) => ({ ...current, [name]: !current[name] }));

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-4 pb-2 pt-4">
        <h2 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
          <Database size={14} /> Schema
        </h2>
        <button
          type="button"
          onClick={() => onRefresh(true)}
          className="qf-icon-button h-7 w-7"
          aria-label="Refresh schema"
          title="Refresh schema"
        >
          <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
        </button>
      </div>

      <div className="px-4 pb-3">
        <div className="relative">
          <Search size={14} className="pointer-events-none absolute left-2.5 top-2.5 text-slate-400" />
          <input
            type="search"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            placeholder="Filter tables and columns"
            aria-label="Filter schema"
            className="qf-input py-1.5 pl-8 text-xs"
          />
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        {loading && !schema && (
          <div className="space-y-2 px-2" aria-hidden="true">
            {[0, 1, 2].map((row) => (
              <div key={row} className="qf-skeleton space-y-2 rounded-lg bg-slate-100 p-3 dark:bg-slate-800">
                <div className="h-3 w-1/2 rounded bg-slate-200 dark:bg-slate-700" />
                <div className="h-2 w-3/4 rounded bg-slate-200 dark:bg-slate-700" />
              </div>
            ))}
          </div>
        )}

        {error && !schema && (
          <div className="mx-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300">
            <div className="flex items-center gap-2 font-medium">
              <AlertTriangle size={14} /> Could not load the schema
            </div>
            <p className="mt-1">{error}</p>
            <button type="button" onClick={() => onRefresh(true)} className="mt-2 font-semibold underline">
              Try again
            </button>
          </div>
        )}

        {!loading && !error && tables.length === 0 && (
          <p className="px-2 text-xs text-slate-500">No tables match “{filter}”.</p>
        )}

        <ul className="space-y-1">
          {tables.map((table) => {
            const open = openTables[table.name] ?? Boolean(filter);
            return (
              <li key={table.name} className="rounded-lg">
                <button
                  type="button"
                  onClick={() => toggle(table.name)}
                  aria-expanded={open}
                  className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-slate-100 dark:hover:bg-slate-800"
                >
                  {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  <Table2 size={14} className="text-slate-400" />
                  <span className="font-mono text-xs font-semibold text-slate-800 dark:text-slate-100">
                    {table.name}
                  </span>
                  {table.system && (
                    <span className="rounded-full bg-slate-200 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-600 dark:bg-slate-700 dark:text-slate-300">
                      system
                    </span>
                  )}
                  <span className="ml-auto text-[11px] text-slate-400">{table.approx_rows} rows</span>
                </button>
                {open && (
                  <ul className="mb-1 ml-7 border-l border-slate-200 pl-2 dark:border-slate-800">
                    {table.columns.map((column) => (
                      <ColumnRow key={`${table.name}.${column.name}`} column={column} />
                    ))}
                  </ul>
                )}
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
