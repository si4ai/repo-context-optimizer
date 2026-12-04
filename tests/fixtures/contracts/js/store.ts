/** A store of items. */
export class Store {
  limit: number = 1;
  get(key: string): string { return key; }
}
export const LIMIT = 3;
/** Open a store. */
export function open(): Store { return new Store(); }
