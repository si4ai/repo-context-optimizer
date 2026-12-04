<script setup lang="ts">
import { add } from "./math";

const props = defineProps<{ start: number }>();
defineEmits<{ (e: "bump", n: number): void }>();
const total = add(props.start, 1);
</script>

<template><b>{{ total }}</b></template>
