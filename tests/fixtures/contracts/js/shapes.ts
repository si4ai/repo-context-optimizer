/** A shape. */
export interface Shape { sides: number; area(): number }
export enum Color { Red, Green = 2 }
export type Id = string | number;
