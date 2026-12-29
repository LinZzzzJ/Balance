<script lang="ts">
  import ExerciseMedia from "./ExerciseMedia.svelte";
  import type { Exercise } from "../lib/types";
  let { exercises }: { exercises: Exercise[] } = $props();
</script>

<div class="exercise-details">
  {#each exercises as exercise}<article class="exercise-detail">
      <ExerciseMedia name={exercise.name} compact />
      <div>
        <strong>{exercise.name}</strong>
        <p class="small muted">
          {exercise.sets.length} 组 · {exercise.sets
            .reduce((n, s) => n + s.weight_kg * s.reps, 0)
            .toLocaleString("zh-CN")} kg × 次
        </p>
        <div class="set-pills">
          {#each exercise.sets as set, i}<span
              >第{i + 1}组 · {set.weight_kg} kg × {set.reps}次</span
            >{/each}
        </div>
      </div>
    </article>{/each}
</div>
