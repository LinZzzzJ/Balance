<script lang="ts">
  import { Plus, Trash2 } from "@lucide/svelte";
  import ExerciseMedia from "./ExerciseMedia.svelte";
  import { resizeSets, exerciseLibrary } from "../lib/exercise-library";
  import type { Exercise } from "../lib/types";
  let {
    exercise = $bindable(),
    onremove,
  }: { exercise: Exercise; onremove: () => void } = $props();
  function groups(count: number) {
    const valid = Math.min(50, Math.max(1, Math.round(count) || 1));
    if (
      valid < exercise.sets.length &&
      !confirm(`减少到${valid}组会移除后面的组记录，是否继续？`)
    )
      return;
    exercise.sets = resizeSets(exercise.sets, valid);
  }
</script>

<div class="exercise-editor illustrated-editor">
  <div class="exercise-editor-head">
    <ExerciseMedia name={exercise.name} compact /><label
      >动作名称<input
        aria-label="动作名称"
        bind:value={exercise.name}
        list="exercise-name-options"
        maxlength="100"
        required
        placeholder="搜索动作或输入自定义名称"
      /></label
    ><button
      type="button"
      class="icon-button danger"
      aria-label="移除动作"
      onclick={onremove}><Trash2 size={17} /></button
    >
  </div>
  <datalist id="exercise-name-options"
    >{#each exerciseLibrary as item}<option value={item.name}
      ></option>{/each}</datalist
  >
  <div class="group-adjust">
    <label
      >组数<input
        type="range"
        aria-label={exercise.name + "组数滑块"}
        min="1"
        max="50"
        step="1"
        value={exercise.sets.length}
        onchange={(e) => groups(Number(e.currentTarget.value))}
      /></label
    ><input
      aria-label={exercise.name + "组数"}
      type="number"
      min="1"
      max="50"
      value={exercise.sets.length}
      onchange={(e) => groups(Number(e.currentTarget.value))}
    />
  </div>
  {#each exercise.sets as set, index}<div class="set-row illustrated-set">
      <span>第{index + 1}组</span><label
        >总外加重量 / kg<input
          type="number"
          aria-label={exercise.name + "第" + (index + 1) + "组重量"}
          min="0"
          max="1000"
          step="0.5"
          bind:value={set.weight_kg}
          required
        /><input
          type="range"
          aria-label={exercise.name + "第" + (index + 1) + "组重量滑块"}
          min="0"
          max="300"
          step="0.5"
          value={Math.min(300, set.weight_kg)}
          oninput={(e) => (set.weight_kg = Number(e.currentTarget.value))}
        /></label
      ><label
        >次数<input
          type="number"
          aria-label={exercise.name + "第" + (index + 1) + "组次数"}
          min="1"
          max="1000"
          bind:value={set.reps}
          required
        /></label
      ><button
        type="button"
        class="icon-button danger"
        disabled={exercise.sets.length <= 1}
        aria-label="移除训练组"
        onclick={() => {
          if (confirm("移除此组记录？")) exercise.sets.splice(index, 1);
        }}><Trash2 size={15} /></button
      >
    </div>{/each}
  <button
    type="button"
    class="text-button"
    disabled={exercise.sets.length >= 50}
    onclick={() => groups(exercise.sets.length + 1)}
    ><Plus size={15} />加一组</button
  >
</div>
