<script>
import Counter from "./Counter.vue";

export default { components: { Counter }, props: { title: String }, emits: ["close"] };
</script>

<template><section>{{ title }}: <Counter :start="2" /></section></template>

<style src="./panel.css"></style>
