import production from "./exercise-production.json";
export const exerciseLibrary = production;
const normalize = (name: string) =>
  name
    .normalize("NFKC")
    .replace(/[\s/·（）()_-]/g, "")
    .toLowerCase();
const aliases: Record<string, string> = {
  卧推: "barbell-bench-press",
  杠铃深蹲: "back-squat",
  侧平举: "dumbbell-lateral-raise",
  哑铃推举: "seated-overhead-press",
  侧平板: "side-plank",
  胸托划船: "chest-supported-row",
  跑步: "treadmill-run",
  步行: "treadmill-walk",
  骑行: "stationary-bike",
  划船机: "rowing-machine",
};
export function resolveExercise(name: string) {
  return (
    production.find(
      (item) => normalize(item.name) === normalize(name) || item.id === name,
    ) || production.find((item) => item.id === aliases[name])
  );
}
export function resizeSets<T extends { reps: number; weight_kg: number }>(
  sets: T[],
  count: number,
) {
  if (!Number.isInteger(count) || count < 1 || count > 50)
    throw new Error("组数必须为1–50");
  const last = sets.at(-1) || { reps: 10, weight_kg: 0 };
  return Array.from({ length: count }, (_, i) => ({ ...(sets[i] || last) }));
}
