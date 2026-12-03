import { expect, it } from "vitest";
import { createSSRApp, h } from "vue";
import { renderToString } from "vue/server-renderer";
import Panel from "../src/Panel.vue";

it("renders the panel and its counter", async () => {
  const html = await renderToString(createSSRApp({ render: () => h(Panel, { title: "t" }) }));
  expect(html).toContain("t: <b>3</b>");
});
