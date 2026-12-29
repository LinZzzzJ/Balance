import { describe, it, expect } from "vitest";
import {
  exerciseLibrary,
  resolveExercise,
  resizeSets,
} from "./exercise-library";
import contracts from "./mobile-contracts.json";
describe("shared illustrated exercise contracts", () => {
  it("has eight movements per group and stable backend mappings", () => {
    expect(exerciseLibrary).toHaveLength(64);
    for (const group of new Set(exerciseLibrary.map((x) => x.body_part)))
      expect(exerciseLibrary.filter((x) => x.body_part === group)).toHaveLength(
        8,
      );
    expect(exerciseLibrary.map((x) => x.id).sort()).toEqual(
      contracts.exercises.map((x) => x.id).sort(),
    );
  });
  it("maps legacy aliases but never guesses an unrelated exercise", () => {
    expect(resolveExercise("卧推")?.id).toBe("barbell-bench-press");
    expect(resolveExercise("高 位 下 拉")?.id).toBe("lat-pulldown");
    expect(resolveExercise("私人自定义动作")).toBeUndefined();
  });
  it("preserves unequal historical sets and clones the last set when extending", () => {
    const original = [
      { weight_kg: 10, reps: 12 },
      { weight_kg: 12, reps: 10 },
    ];
    const expanded = resizeSets(original, 4);
    expect(expanded.map((x) => x.weight_kg)).toEqual([10, 12, 12, 12]);
    expanded[2].weight_kg = 15;
    expect(expanded[1].weight_kg).toBe(12);
    expect(original[1].weight_kg).toBe(12);
    expect(resizeSets(original, 1)).toEqual([original[0]]);
    expect(() => resizeSets(original, 51)).toThrow();
  });
});
