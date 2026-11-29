/** CSV export helpers. Cells are escaped for RFC 4180 and formula-injection safe. */

const RISKY_PREFIX = /^[=+\-@]/;

export function escapeCell(value) {
  if (value === null || value === undefined) return '';
  let text = String(value);
  if (RISKY_PREFIX.test(text)) text = `'${text}`;
  if (/[",\r\n]/.test(text)) text = `"${text.replace(/"/g, '""')}"`;
  return text;
}

export function toCsv(columns, rows) {
  const header = columns.map(escapeCell).join(',');
  const body = rows.map((row) => row.map(escapeCell).join(','));
  // UTF-8 BOM keeps Excel happy with non-ASCII names; CRLF per RFC 4180.
  return `\uFEFF${[header, ...body].join('\r\n')}\r\n`;
}

export function timestampedFilename(date = new Date()) {
  const pad = (value) => String(value).padStart(2, '0');
  const stamp =
    `${date.getFullYear()}${pad(date.getMonth() + 1)}${pad(date.getDate())}` +
    `-${pad(date.getHours())}${pad(date.getMinutes())}${pad(date.getSeconds())}`;
  return `queryflow-${stamp}.csv`;
}

export function downloadCsv(columns, rows, filename = timestampedFilename()) {
  const blob = new Blob([toCsv(columns, rows)], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  return filename;
}
