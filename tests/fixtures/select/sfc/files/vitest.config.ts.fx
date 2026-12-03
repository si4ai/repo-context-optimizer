import vue from "@vitejs/plugin-vue";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { getViteConfig } from "astro/config";

export default getViteConfig({
  plugins: [vue(), svelte()],
  test: { include: ["tests/**/*.test.ts"], environment: "node" },
});
