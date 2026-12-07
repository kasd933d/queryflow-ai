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
} from 'lucide-react';

function ColumnRow({ column }) {
  const isPrimary = column.key === 'PRI';
  const isUnique = column.key === 'UNI';
  const isForeign = Boolean(column.references);

  return (
    <li className="qf-col">
      <span className="qf-col-name">{column.name}</span>
      <span className="qf-type">{column.column_type}</span>
      {isPrimary && (
        <span title="Primary key" aria-label="Primary key">
          <KeyRound size={10} style={{ color: 'var(--qf-accent)' }} />
        </span>
      )}
      {isUnique && (
        <span title="Unique" aria-label="Unique">
          <KeyRound size={10} style={{ color: 'var(--qf-muted)' }} />
        </span>
      )}
      {isForeign && (
        <span title={`Foreign key → ${column.references}`} aria-label={`Foreign key to ${column.references}`}>
          <Link2 size={10} style={{ color: 'var(--qf-faint)' }} />
        </span>
      )}
      {!column.is_nullable && <span className="qf-toggle-small">NN</span>}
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
      .filter((table) => table.columns.length > 0 || table.name.toLowerCase().includes(needle));
  }, [schema, filter]);

  const toggle = (name) => setOpenTables((current) => ({ ...current, [name]: !current[name] }));

  return (
    <div className="flex h-full flex-col">
      <div className="qf-side-head">
        <h2 className="qf-section-title">
          <Database size={12} /> Schema
        </h2>
        <button
          type="button"
          onClick={() => onRefresh(true)}
          className="qf-icon-btn h-7 w-7"
          aria-label="Refresh schema"
          title="Refresh schema"
        >
          <RefreshCw size={13} className={loading ? 'qf-spin' : ''} />
        </button>
      </div>

      <div className="qf-search">
        <Search size={13} />
        <input
          type="search"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
          placeholder="Filter tables and columns"
          aria-label="Filter schema"
          className="qf-input"
        />
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        {loading && !schema && (
          <div className="space-y-2 px-2" aria-hidden="true">
            {[0, 1, 2].map((row) => (
              <div key={row}>
                <div className="qf-skeleton h-3 w-1/2" />
                <div className="qf-skeleton mt-2 h-2 w-3/4" />
              </div>
            ))}
          </div>
        )}

        {error && !schema && (
          <div
            className="mx-1 rounded-lg p-3 text-[12px]"
            style={{
              border: '1px solid color-mix(in srgb, var(--qf-danger) 30%, transparent)',
              background: 'var(--qf-danger-wash)',
              color: 'var(--qf-danger)',
            }}
          >
            <div className="flex items-center gap-2 font-medium">
              <AlertTriangle size={13} /> Could not load the schema
            </div>
            <p className="mt-1">{error}</p>
            <button type="button" onClick={() => onRefresh(true)} className="mt-2 font-semibold underline">
              Try again
            </button>
          </div>
        )}

        {!loading && !error && tables.length === 0 && (
          <p className="px-2 text-[12px]" style={{ color: 'var(--qf-muted)' }}>
            No tables match “{filter}”.
          </p>
        )}

        <ul className="qf-list space-y-0.5">
          {tables.map((table) => {
            const open = openTables[table.name] ?? Boolean(filter);
            return (
              <li key={table.name}>
                <button
                  type="button"
                  onClick={() => toggle(table.name)}
                  aria-expanded={open}
                  className="qf-tree-row"
                >
                  {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                  <span className="qf-table-name">{table.name}</span>
                  {table.system && <span className="qf-toggle-small">system</span>}
                  <span className="qf-rows">{table.approx_rows} rows</span>
                </button>
                {open && (
                  <ul className="qf-columns">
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
