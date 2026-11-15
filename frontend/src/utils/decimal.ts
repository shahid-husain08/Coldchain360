/**
 * Safe Decimal Utility for ColdChain360 Frontend
 *
 * Prevents IEEE-754 floating point arithmetic issues (e.g. 0.1 + 0.2 = 0.30000000000000004).
 * Uses BigInt scaled to 4 decimal places (factor: 10,000) for all monetary, capacity,
 * and tally calculations.
 */

const SCALE_DECIMALS = 4;
const SCALE_FACTOR = 10000n;

/**
 * Normalizes any string, number, or nullish value into a BigInt scaled by 10^4.
 */
export function parseDecimalToBigInt(val: string | number | null | undefined): bigint {
  if (val === null || val === undefined) {
    return 0n;
  }

  const str = typeof val === 'number' ? val.toString() : val.trim();
  if (!str || str === '' || isNaN(Number(str))) {
    return 0n;
  }

  const isNegative = str.startsWith('-');
  const cleanStr = isNegative ? str.slice(1) : str;

  const parts = cleanStr.split('.');
  const integerPart = parts[0] || '0';
  let fractionPart = parts[1] || '';

  if (fractionPart.length > SCALE_DECIMALS) {
    fractionPart = fractionPart.slice(0, SCALE_DECIMALS);
  } else {
    fractionPart = fractionPart.padEnd(SCALE_DECIMALS, '0');
  }

  const combined = BigInt(integerPart) * SCALE_FACTOR + BigInt(fractionPart);
  return isNegative ? -combined : combined;
}

/**
 * Formats a scaled BigInt back to a decimal string.
 * @param val Scaled BigInt
 * @param minDecimals Minimum fractional digits (default 2)
 * @param maxDecimals Maximum fractional digits (default 2)
 */
export function formatBigIntToDecimal(
  val: bigint,
  minDecimals: number = 2,
  maxDecimals: number = 2
): string {
  const isNegative = val < 0n;
  const absVal = isNegative ? -val : val;

  const integerPart = absVal / SCALE_FACTOR;
  const fractionBigInt = absVal % SCALE_FACTOR;
  let fractionStr = fractionBigInt.toString().padStart(SCALE_DECIMALS, '0');

  // Truncate or trim based on maxDecimals
  if (maxDecimals < SCALE_DECIMALS) {
    fractionStr = fractionStr.slice(0, maxDecimals);
  }

  // Ensure minimum decimals
  if (fractionStr.length < minDecimals) {
    fractionStr = fractionStr.padEnd(minDecimals, '0');
  }

  const result = `${integerPart}.${fractionStr}`;
  return isNegative ? `-${result}` : result;
}

/**
 * Validates whether a value is a valid non-empty decimal number string.
 */
export function isValidDecimal(val: string | number | null | undefined): boolean {
  if (val === null || val === undefined) return false;
  const str = typeof val === 'number' ? val.toString() : val.trim();
  if (!str) return false;
  // Match standard decimal number: optional sign, digits, optional decimal point with digits
  return /^-?\d+(\.\d+)?$/.test(str);
}

/**
 * Validates whether a value is a strictly positive decimal (> 0).
 */
export function isPositiveDecimal(val: string | number | null | undefined): boolean {
  if (!isValidDecimal(val)) return false;
  const parsed = parseDecimalToBigInt(val);
  return parsed > 0n;
}

/**
 * Safely sums multiple decimal values without floating-point errors.
 */
export function addDecimals(...vals: (string | number | null | undefined)[]): string {
  let total = 0n;
  for (const v of vals) {
    total += parseDecimalToBigInt(v);
  }
  return formatBigIntToDecimal(total, 2, 2);
}

/**
 * Safely subtracts b from a (a - b).
 */
export function subtractDecimals(
  a: string | number | null | undefined,
  b: string | number | null | undefined
): string {
  const diff = parseDecimalToBigInt(a) - parseDecimalToBigInt(b);
  return formatBigIntToDecimal(diff, 2, 2);
}

/**
 * Compares two decimal values.
 * Returns:
 *  -1 if a < b
 *   0 if a == b
 *   1 if a > b
 */
export function compareDecimals(
  a: string | number | null | undefined,
  b: string | number | null | undefined
): number {
  const diff = parseDecimalToBigInt(a) - parseDecimalToBigInt(b);
  if (diff < 0n) return -1;
  if (diff > 0n) return 1;
  return 0;
}

/**
 * Checks whether two decimal values are exactly equal.
 */
export function isEqualDecimals(
  a: string | number | null | undefined,
  b: string | number | null | undefined
): boolean {
  return compareDecimals(a, b) === 0;
}

/**
 * Formats a decimal string to standard 2 decimal places for display.
 */
export function formatDecimal(val: string | number | null | undefined): string {
  if (val === null || val === undefined || val === '') return '0.00';
  const parsed = parseDecimalToBigInt(val);
  return formatBigIntToDecimal(parsed, 2, 2);
}

/**
 * Formats a decimal amount as Indian Rupee currency (₹).
 */
export function formatCurrency(val: string | number | null | undefined): string {
  const dec = formatDecimal(val);
  return `₹${dec}`;
}

export const add = addDecimals;
export const subtract = subtractDecimals;



