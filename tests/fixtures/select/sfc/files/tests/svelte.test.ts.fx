import { expect, it } from "vitest";
import { render } from "svelte/server";
import Card from "../src/Card.svelte";

it("renders the card and its badge", () => {
  expect(render(Card, { props: { title: "c" } }).body).toContain("c <span>n=3</span>");
});
