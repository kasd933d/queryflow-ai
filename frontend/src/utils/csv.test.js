import { describe, expect, it } from 'vitest';
import { escapeCell, timestampedFilename, toCsv } from './csv.js';

describe('escapeCell', () => {
  it('renders null and undefined as empty strings', () => {
    expect(escapeCell(null)).toBe('');
    expect(escapeCell(undefined)).toBe('');
  });

  it('quotes values containing commas, quotes or newlines', () => {
    expect(escapeCell('Karachi, PK')).toBe('"Karachi, PK"');
    expect(escapeCell('He said "hi"')).toBe('"He said ""hi"""');
    expect(escapeCell('line1\nline2')).toBe('"line1\nline2"');
  });

  it('neutralises spreadsheet formula injection', () => {
    expect(escapeCell('=SUM(A1)')).toBe("'=SUM(A1)");
    expect(escapeCell('+92')).toBe("'+92");
    expect(escapeCell('-5')).toBe("'-5");
    expect(escapeCell('@cmd')).toBe("'@cmd");
  });

  it('leaves ordinary numbers and text alone', () => {
    expect(escapeCell(42)).toBe('42');
    expect(escapeCell('Ali Khan')).toBe('Ali Khan');
  });
});

describe('toCsv', () => {
  it('writes a BOM, header row and CRLF line endings', () => {
    const csv = toCsv(['id', 'name'], [
      [1, 'Ali Khan'],
      [2, 'Ayesha, Siddiqui'],
    ]);

    expect(csv.startsWith('\uFEFF')).toBe(true);
    expect(csv).toBe('\uFEFFid,name\r\n1,Ali Khan\r\n2,"Ayesha, Siddiqui"\r\n');
  });
});

describe('timestampedFilename', () => {
  it('uses queryflow-YYYYMMDD-HHmmss.csv', () => {
    expect(timestampedFilename(new Date(2026, 0, 5, 7, 8, 9))).toBe('queryflow-20260105-070809.csv');
  });
});
