import { tax } from './tax.js';

export function line(x) {
  return `tax=${tax(x)}`;
}
