<script setup lang="ts">
import Item from "./Item.vue";
import { ref } from "vue";
export const LIMIT = 3;
/** Count the items shown. */
export function count(items: string[]): number {
  return items.length;
}
</script>
<template><Item name="a" /></template>
