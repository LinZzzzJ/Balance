import { site, loadSite } from "./site.svelte";
import { isMobile, clearMobileConnection, syncConnected } from "./mobile";
import { api, ApiError, resetRecordVersions } from "./api";
import { loadTrends } from "./tracking";
export { shiftDate } from "./tracking";
import type {
  Activity,
  AIConfig,
  Day,
  Me,
  Page,
  Plan,
  Profile,
  TrendDay,
  User,
  RuntimeCapabilities,
} from "./types";

export const app = $state({
  user: null as User | null,
  profile: null as Profile | null,
  ai: null as AIConfig | null,
  runtime: null as RuntimeCapabilities | null,
  activities: [] as Activity[],
  date: "",
  today: "",
  page: "dashboard" as Page,
  day: null as Day | null,
  trends: [] as TrendDay[],
  plans: [] as Plan[],
  loading: true,
  busy: false,
  dayLoading: false,
  dayError: "",
  trendsLoading: false,
  trendsError: false,
  notice: "",
  noticeError: false,
  menuOpen: false,
});
let source: EventSource | null = null;
let activeRead: AbortController | undefined;
let noticeTimer: ReturnType<typeof setTimeout> | undefined;
let eventTimer: ReturnType<typeof setTimeout> | undefined;
const formats = new Map<number, Intl.NumberFormat>();

export function number(value: number | null | undefined, digits = 0): string {
  if (value == null || !Number.isFinite(value)) return "—";
  let format = formats.get(digits);
  if (!format) {
    format = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: digits });
    formats.set(digits, format);
  }
  return format.format(value);
}
export function notify(message: string, error = false) {
  app.notice = message;
  app.noticeError = error;
  clearTimeout(noticeTimer);
  if (!error)
    noticeTimer = setTimeout(() => {
      if (app.notice === message) app.notice = "";
    }, 3500);
}
// A day change supersedes both its detail read and all remaining trend batches.
export async function refresh(coalesce = false) {
  if (!app.user || !app.date) return;
  activeRead?.abort();
  const { signal } = (activeRead = new AbortController());
  const selected = app.date;
  const current = () => !signal.aborted && selected === app.date && !!app.user;
  app.dayLoading = true;
  app.trendsError = false;
  app.trendsLoading = false;
  if (coalesce) {
    await new Promise((resolve) => setTimeout(resolve, 90));
    if (!current()) return;
  }
  try {
    const day = await api.get<Day>(`/days/${selected}`, signal);
    if (!current()) return;
    app.day = day;
    app.dayError = "";
    if (isMobile && day.profile) app.profile = day.profile;
    // The editor and dashboard only require the selected day.
    app.trendsLoading = true;
    void loadTrends(selected, current, signal).then(
      (trend) => {
        if (!current()) return;
        app.trends = trend.days;
        app.plans = trend.plans;
        app.trendsLoading = false;
      },
      () => {
        if (!current()) return;
        app.trendsLoading = false;
        app.trendsError = true;
      },
    );
  } catch (error) {
    if (current()) {
      app.dayError =
        error instanceof Error ? error.message : "当天记录加载失败";
      throw error;
    }
  } finally {
    if (current()) app.dayLoading = false;
  }
}
export async function perform(
  action: () => Promise<unknown>,
  message = "已保存",
) {
  if (app.busy) return false;
  app.busy = true;
  try {
    await action();
    try {
      await refresh();
    } catch {
      // A confirmed mutation must not be offered for submission a second time.
      notify("操作已完成，但记录刷新失败，请重试读取", true);
      return true;
    }
    if (message) notify(message);
    return true;
  } catch (error) {
    notify(error instanceof Error ? error.message : "操作失败，请重试", true);
    return false;
  } finally {
    app.busy = false;
  }
}
// Subscribe before the first snapshot. Reconnects still need a catch-up read.
// A proxy that buffers SSE must not block startup.
export async function connectEvents() {
  source?.close();
  clearTimeout(eventTimer);
  if (isMobile) return;
  const stream = (source = new EventSource("/api/events"));
  const schedule = () => {
    if (source !== stream) return;
    clearTimeout(eventTimer);
    eventTimer = setTimeout(() => void refresh().catch(() => {}), 80);
  };
  stream.onmessage = schedule;
  await new Promise<void>((resolve) => {
    let waiting = true;
    const start = () => {
      clearTimeout(timer);
      waiting = false;
      resolve();
    };
    const timer = setTimeout(start, 300);
    stream.addEventListener("error", start, { once: true });
    stream.addEventListener("ready", () => (waiting ? start() : schedule()));
  });
}
export async function init() {
  app.loading = true;
  try {
    // Even an immediate 401 must wait for the invitation and privacy settings.
    const [config, session] = await Promise.allSettled([
      isMobile ? undefined : loadSite(),
      api.get<Me & { policy_accepted?: boolean }>("/me"),
    ]);
    if (config.status === "rejected") throw config.reason;
    if (session.status === "rejected") throw session.reason;
    const me = session.value;
    app.user = me.user;
    app.profile = me.profile;
    app.ai = me.ai;
    app.runtime = me.runtime || null;
    site.accepted = me.policy_accepted ?? site.mode !== "server";
    app.activities = me.activities;
    app.today = me.today;
    app.date ||= me.today;
    if (!me.profile && site.mode !== "server") app.page = "settings";
    if (site.mode === "server" && !site.accepted) return;
    await connectEvents();
    await refresh();
    void syncConnected();
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401))
      notify(error instanceof Error ? error.message : "无法连接本地服务", true);
  } finally {
    app.loading = false;
  }
}
export async function logout() {
  await api.post("/auth/logout");
  source?.close();
  source = null;
  if (isMobile) await clearMobileConnection();
  clearTimeout(eventTimer);
  clearTimeout(noticeTimer);
  activeRead?.abort();
  resetRecordVersions();
  app.dayLoading = app.trendsLoading = app.trendsError = false;
  app.dayError = "";
  app.menuOpen = false;
  app.user = null;
  app.profile = null;
  app.day = null;
  app.trends = [];
  app.plans = [];
  app.date = "";
  app.ai = null;
  app.runtime = null;
  app.notice = "";
  app.page = "dashboard";
}
export async function selectDate(value: string) {
  const changed = app.date !== value;
  if (changed) {
    app.trends = [];
    app.plans = [];
    app.day = null;
    app.dayError = "";
    app.date = value;
  }
  await refresh(changed);
}
export function navigate(page: Page) {
  app.page = page;
  app.menuOpen = false;
  window.scrollTo({ top: 0, behavior: "instant" });
}
