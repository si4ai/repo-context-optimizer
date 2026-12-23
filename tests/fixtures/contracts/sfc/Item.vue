<script setup lang="ts">
/** The item component. */
defineProps<{
  /** The item name. */
  name: string
}>()
</script>
<template><p>{{ name }}</p></template>
