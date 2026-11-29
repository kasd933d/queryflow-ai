import { describe, expect, it } from 'vitest';
import {
  isCardSubmittable,
  REQUIRED_MESSAGE,
  validateField,
  validateFields,
} from './validation.js';

const email = { column: 'email', required: true, max_length: 150, read_only: false };
const name = { column: 'name', required: true, max_length: 100, read_only: false };
const phone = { column: 'phone', required: false, max_length: 20, read_only: false };
const price = { column: 'price', required: true, read_only: false };
const stock = { column: 'stock_quantity', required: false, read_only: false };
const quantity = { column: 'quantity', required: true, read_only: false };

describe('validateField', () => {
  it('requires a missing required field', () => {
    expect(validateField(email, '')).toBe(REQUIRED_MESSAGE);
    expect(validateField(email, '   ')).toBe(REQUIRED_MESSAGE);
  });

  it('accepts optional blank values', () => {
    expect(validateField(phone, '')).toBeNull();
  });

  it('validates emails', () => {
    expect(validateField(email, 'sara@test.com')).toBeNull();
    expect(validateField(email, 'not-an-email')).toMatch(/valid email/);
  });

  it('validates phone numbers', () => {
    expect(validateField(phone, '+92-300-1111111')).toBeNull();
    expect(validateField(phone, '12')).toMatch(/valid phone/);
  });

  it('enforces the name length', () => {
    expect(validateField(name, 'x'.repeat(101))).toMatch(/100 characters/);
  });

  it('validates money with at most two decimals', () => {
    expect(validateField(price, '59.99')).toBeNull();
    expect(validateField(price, '0')).toMatch(/greater than 0/);
    expect(validateField(price, '12.345')).toMatch(/2 decimal places/);
    expect(validateField(price, '100000000')).toMatch(/at most/);
  });

  it('validates whole-number stock and quantity', () => {
    expect(validateField(stock, '40')).toBeNull();
    expect(validateField(stock, '1.5')).toMatch(/whole number/);
    expect(validateField(stock, '-1')).toMatch(/negative/);
    expect(validateField(quantity, '0')).toMatch(/at least 1/);
  });

  it('ignores read-only computed fields', () => {
    expect(validateField({ column: 'total_amount', required: true, read_only: true }, '')).toBeNull();
  });
});

describe('validateFields and isCardSubmittable', () => {
  const fields = [name, email, phone];

  it('collects per-column errors', () => {
    const errors = validateFields(fields, { name: 'Sara', email: 'bad', phone: '' });
    expect(Object.keys(errors)).toEqual(['email']);
  });

  it('blocks submit until required fields are valid', () => {
    expect(isCardSubmittable(fields, { name: '', email: '' })).toBe(false);
    expect(isCardSubmittable(fields, { name: 'Sara', email: 'sara@test.com' })).toBe(true);
  });

  it('counts server-side errors too', () => {
    expect(
      isCardSubmittable(fields, { name: 'Sara', email: 'sara@test.com' }, { email: 'duplicate' }),
    ).toBe(false);
  });
});
