import { expect, it } from "vitest";
import { experimental_AstroContainer as AstroContainer } from "astro/container";
import Page from "../src/Page.astro";

it("renders the page and its greeting", async () => {
  const container = await AstroContainer.create();
  expect(await container.renderToString(Page)).toContain("<p>Hello world</p>");
});
