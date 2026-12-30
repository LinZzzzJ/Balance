import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { app, logout, perform, refresh, selectDate } from "./state.svelte";
import { api } from "./api";
import { loadTrends } from "./tracking";

vi.mock("./api", () => ({
  api: { get: vi.fn(), post: vi.fn() },
  resetRecordVersions: vi.fn(),
}));
vi.mock("./mobile", () => ({ isMobile: false }));

beforeEach(() => {
  vi.useFakeTimers();
  app.user = { id: "test", username: "test", is_admin: false };
  app.date = "2026-12-28";
});
afterEach(async () => {
  await logout();
  vi.resetAllMocks();
  vi.useRealTimers();
});

it("coalesces consecutive date changes and never applies the superseded day", async () => {
  let finish!: (value: unknown) => void;
  const get = vi.mocked(api.get);
  get
    .mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    )
    .mockResolvedValueOnce({ date: "2026-12-26" })
    .mockResolvedValueOnce({ days: [], plans: [] });
  const first = refresh();
  const second = selectDate("2026-12-27");
  const last = selectDate("2026-12-26");
  expect(get.mock.calls[0][1]?.aborted).toBe(true);
  await vi.advanceTimersByTimeAsync(100);
  await Promise.all([second, last]);
  finish({ date: "2026-12-28" });
  await first;
  expect(app.day?.date).toBe("2026-12-26");
  expect(
    get.mock.calls
      .filter(([url]) => url.startsWith("/days/"))
      .map(([url]) => url),
  ).toEqual(["/days/2026-12-28", "/days/2026-12-26"]);
});

it("distinguishes a confirmed write from a failed read until retry succeeds", async () => {
  const save = vi.fn().mockResolvedValue(undefined);
  vi.mocked(api.get)
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({ date: app.date })
    .mockResolvedValueOnce({ days: [], plans: [] });
  expect(await perform(save)).toBe(true);
  const retry = refresh();
  expect(app.dayError).toBe("offline");
  await retry;
  expect(app.dayError).toBe("");
  expect(save).toHaveBeenCalledTimes(1);
});

it("does not hold the editor open for trend history or apply it after logout", async () => {
  let finish!: (value: Awaited<ReturnType<typeof loadTrends>>) => void;
  vi.mocked(api.get)
    .mockResolvedValueOnce({ date: app.date })
    .mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
  await refresh();
  expect(app.dayLoading).toBe(false);
  expect(app.trendsLoading).toBe(true);
  await logout();
  finish({ days: [], plans: [] });
  await vi.advanceTimersByTimeAsync(0);
  expect(app.user).toBeNull();
  expect(app.trendsLoading).toBe(false);
  expect(app.day).toBeNull();
});
