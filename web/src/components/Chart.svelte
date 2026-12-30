<script lang="ts">
  import { onMount } from "svelte";
  import type { EChartsOption } from "echarts";
  let {
    option,
    height = 230,
    label = "数据图表",
  }: { option: EChartsOption; height?: number; label?: string } = $props();
  let element: HTMLDivElement;
  let chart = $state.raw<import("echarts/core").ECharts>();
  let failed = $state(false);
  let disposed = false;

  async function load() {
    failed = false;
    try {
      const engine = await import("../lib/chart-engine");
      if (!disposed) chart = engine.init(element);
    } catch {
      if (!disposed) failed = true;
    }
  }
  onMount(() => {
    const size = new ResizeObserver(() => {
      if (chart && (element.clientWidth !== chart.getWidth() ||
          element.clientHeight !== chart.getHeight())) chart.resize();
    });
    size.observe(element);
    const visible = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      visible.disconnect();
      void load();
    }, { rootMargin: "200px" });
    visible.observe(element);
    return () => {
      disposed = true;
      visible.disconnect();
      size.disconnect();
      chart?.dispose();
    };
  });
  $effect(() => {
    chart?.setOption({
      ...option,
      aria: { enabled: true },
      animation: !matchMedia("(prefers-reduced-motion: reduce)").matches,
    }, true);
  });
</script>

{#if failed}
  <button class="text-button" onclick={() => void load()}>图表加载失败，点击重试</button>
{/if}
<div
  bind:this={element}
  class="chart"
  style:height="{height}px"
  role="img"
  aria-label={label}
></div>
