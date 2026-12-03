import { cents } from './money.js';

export const RATE = 0.1;

export function tax(x) {
  return cents(x * RATE);
}
