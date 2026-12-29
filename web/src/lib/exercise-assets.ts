export interface Asset {
  id: string;
  animated: string;
  still: string;
}
let loading: Promise<Map<string, Asset>> | undefined;
export function loadExerciseAssets() {
  return (loading ||= (async () => {
    const response = await fetch("/exercise-media/manifest.json", {
      cache: "no-cache",
    });
    if (!response.ok) return new Map<string, Asset>();
    const manifest = await response.json();
    const map = new Map<string, Asset>();
    if (
      manifest.format !== "fittrack-exercise-assets" ||
      manifest.version !== 1 ||
      !Array.isArray(manifest.exercises)
    )
      return map;
    for (const asset of manifest.exercises)
      if (
        /^[a-z0-9-]+$/.test(asset.id) &&
        asset.animated === `animated/${asset.id}.webp` &&
        asset.still === `still/${asset.id}.webp`
      )
        map.set(asset.id, asset);
    return map;
  })().catch(() => new Map<string, Asset>()));
}
