import { describe, it, expect } from 'vitest';
import {
  parseDecimalToBigInt,
  formatBigIntToDecimal,
  addDecimals,
  subtractDecimals,
  compareDecimals,
  isEqualDecimals,
  isPositiveDecimal,
  isValidDecimal,
  formatDecimal,
} from '../utils/decimal';

describe('Safe Decimal Utility', () => {
  it('correctly handles basic decimal values and preserves precision', () => {
    expect(parseDecimalToBigInt('100.50')).toBe(1005000n);
    expect(formatBigIntToDecimal(1005000n)).toBe('100.50');
    expect(parseDecimalToBigInt('0.01')).toBe(100n);
    expect(parseDecimalToBigInt('0')).toBe(0n);
    expect(parseDecimalToBigInt(null)).toBe(0n);
  });

  it('avoids classical IEEE-754 floating point addition flaws (0.1 + 0.2 = 0.30)', () => {
    // In standard JS: 0.1 + 0.2 === 0.30000000000000004
    const result = addDecimals('0.1', '0.2');
    expect(result).toBe('0.30');
  });

  it('safely sums multiple allocation quantities', () => {
    const total = addDecimals('125.75', '250.25', '124.00');
    expect(total).toBe('500.00');
  });

  it('correctly subtracts decimals and handles negative results', () => {
    expect(subtractDecimals('500.00', '350.50')).toBe('149.50');
    expect(subtractDecimals('100.00', '150.00')).toBe('-50.00');
  });

  it('accurately compares decimals', () => {
    expect(compareDecimals('100.50', '100.5000')).toBe(0);
    expect(compareDecimals('100.51', '100.50')).toBe(1);
    expect(compareDecimals('99.99', '100.00')).toBe(-1);
    expect(isEqualDecimals('500', '500.00')).toBe(true);
    expect(isEqualDecimals('500.01', '500.00')).toBe(false);
  });

  it('validates decimal strings', () => {
    expect(isValidDecimal('123.45')).toBe(true);
    expect(isValidDecimal('0')).toBe(true);
    expect(isValidDecimal('abc')).toBe(false);
    expect(isValidDecimal('')).toBe(false);

    expect(isPositiveDecimal('0.01')).toBe(true);
    expect(isPositiveDecimal('0')).toBe(false);
    expect(isPositiveDecimal('-5')).toBe(false);
  });

  it('formats decimals with 2 decimal places', () => {
    expect(formatDecimal('123')).toBe('123.00');
    expect(formatDecimal('123.4')).toBe('123.40');
    expect(formatDecimal('123.456')).toBe('123.45');
    expect(formatDecimal(null)).toBe('0.00');
  });
});
