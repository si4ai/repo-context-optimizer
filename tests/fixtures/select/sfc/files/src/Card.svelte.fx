<script>
  import Badge from "./Badge.svelte";

  export let title = "card";
</script>

<div>{title} <Badge n={3} /></div>
