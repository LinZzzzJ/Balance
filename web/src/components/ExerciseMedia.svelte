<script lang="ts">
  import { onMount } from "svelte";
  import { Image as ImageIcon } from "@lucide/svelte";
  import { resolveExercise } from "../lib/exercise-library";
  import { loadExerciseAssets, type Asset } from "../lib/exercise-assets";
  let {
    name,
    id,
    compact = false,
  }: { name: string; id?: string; compact?: boolean } = $props();
  let host: HTMLDivElement,
    active = $state(false),
    paused = $state(false),
    reduced = $state(false),
    failed = $state(false),
    asset = $state<Asset | null>(null);
  const identity = $derived(id || resolveExercise(name)?.id);
  $effect(() => {
    const selected = identity;
    let alive = true;
    failed = false;
    asset = null;
    if (selected)
      void loadExerciseAssets().then((map) => {
        if (alive) asset = map.get(selected) || null;
      });
    return () => (alive = false);
  });
  onMount(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const change = () => (reduced = media.matches);
    change();
    media.addEventListener("change", change);
    const observer = new IntersectionObserver(
      ([entry]) => (active = entry.isIntersecting),
    );
    observer.observe(host);
    return () => {
      observer.disconnect();
      media.removeEventListener("change", change);
    };
  });
</script>

<div bind:this={host} class="exercise-media" class:compact>
  {#if asset}<img
      src={"/exercise-media/" +
        (active && !paused && !reduced && !failed
          ? asset.animated
          : asset.still)}
      alt={name + "动作演示"}
      loading="lazy"
      onerror={() => (failed = true)}
    /><button
      class="motion-toggle"
      type="button"
      onclick={() => (paused = !paused)}
      aria-label={(paused ? "播放" : "暂停") + name + "动画"}
      >{paused || reduced ? "静态" : "暂停"}</button
    >{:else}<div class="media-pending">
      <ImageIcon size={compact ? 20 : 30} /><span
        >{identity ? "演示素材待补充" : "暂无匹配演示"}</span
      >
    </div>{/if}
</div>
