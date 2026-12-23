/** A store of items. */
@Injectable()
export class Store {
  limit: number = 1;
  protected tag: string = "";
  get(key: string): string { return key; }
}
export const LIMIT = 3;
/** Open a store. */
export function open(): Store { return new Store(); }
