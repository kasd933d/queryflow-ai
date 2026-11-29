/** Client-side insert validation mirroring the server rules (the server stays authoritative). */

export const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/;
export const PHONE_RE = /^\+?[0-9()\- ]+$/;
export const INT_RE = /^-?\d+$/;
export const STATUS_OPTIONS = ['pending', 'paid', 'shipped', 'delivered', 'cancelled'];

export const REQUIRED_MESSAGE = 'Required — not provided';

const isBlank = (value) => value === null || value === undefined || String(value).trim() === '';

export function validateField(field, value) {
  if (field.read_only) return null;
  const text = isBlank(value) ? '' : String(value).trim();

  if (!text) return field.required ? REQUIRED_MESSAGE : null;

  if (field.max_length && text.length > field.max_length) {
    return `Use at most ${field.max_length} characters.`;
  }

  switch (field.column) {
    case 'email':
    case 'customer_email':
      return EMAIL_RE.test(text.toLowerCase()) ? null : 'Enter a valid email address.';
    case 'phone': {
      const digits = text.replace(/\D/g, '');
      if (!PHONE_RE.test(text) || digits.length < 7 || text.length > 20) {
        return 'Enter a valid phone number (7-20 characters).';
      }
      return null;
    }
    case 'price': {
      const number = Number(text.replace(/[,$]/g, ''));
      if (!Number.isFinite(number)) return 'Price must be a number.';
      if (number <= 0) return 'Price must be greater than 0.';
      if (number > 99999999.99) return 'Price must be at most 99999999.99.';
      if ((text.split('.')[1] || '').length > 2) return 'Price can have at most 2 decimal places.';
      return null;
    }
    case 'stock_quantity': {
      if (!INT_RE.test(text)) return 'Stock quantity must be a whole number.';
      return Number(text) < 0 ? 'Stock quantity cannot be negative.' : null;
    }
    case 'quantity': {
      if (!INT_RE.test(text)) return 'Quantity must be a whole number.';
      return Number(text) < 1 ? 'Quantity must be at least 1.' : null;
    }
    case 'status':
      return STATUS_OPTIONS.includes(text) ? null : `Status must be one of: ${STATUS_OPTIONS.join(', ')}.`;
    default:
      return null;
  }
}

export function validateFields(fields, values) {
  const errors = {};
  fields.forEach((field) => {
    if (field.read_only) return;
    const message = validateField(field, values[field.column]);
    if (message) errors[field.column] = message;
  });
  return errors;
}

export function isCardSubmittable(fields, values, serverErrors = {}) {
  const errors = { ...validateFields(fields, values), ...serverErrors };
  return Object.keys(errors).length === 0;
}

/** Only editable fields are sent back; the server re-validates anyway. */
export function editableValues(fields, values) {
  const payload = {};
  fields.forEach((field) => {
    if (field.read_only) return;
    payload[field.column] = values[field.column] ?? null;
  });
  return payload;
}
