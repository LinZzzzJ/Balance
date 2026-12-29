export interface Policy {
  version: string;
  title: string;
  paragraphs: string[];
  ai_scopes: Record<string, string>;
}
export const site = $state({
  mode: "local" as "local" | "server",
  policy: null as Policy | null,
  accepted: false,
  configured: false,
});
export async function loadSite() {
  const response = await fetch("/api/public/config", {
    credentials: "same-origin",
    cache: "no-store",
  });
  if (response.ok) {
    const config = await response.json();
    site.mode = config.mode;
    site.policy = config.policy;
    site.configured = true;
  }
}
