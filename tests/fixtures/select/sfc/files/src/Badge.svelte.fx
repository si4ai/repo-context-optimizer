<script lang="ts">
  import { label } from "./label";

  let { n }: { n: number } = $props();
</script>

<span>{label(n)}</span>
