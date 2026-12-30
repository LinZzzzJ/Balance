import { site } from "./site.svelte";
import { ensureCompatible } from "./compatibility.svelte";
import { apiOrigin, authHeader, loadMobileConnection } from "./mobile";
import { isMobile } from "./mobile";

let versions: Record<string, string> = {};
export function resetRecordVersions() {
  versions = {};
}
export const recordVersion = (path: string) => versions[path];
export function setRecordVersions(value: Record<string, string>) {
  versions = { ...versions, ...value };
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
export async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  version?: string,
  signal?: AbortSignal,
): Promise<T> {
  await loadMobileConnection();
  if (isMobile) {
    try {
      const { localRequest } = await import("./local-api");
      return await localRequest<T>(method, path, body);
    } catch (error) {
      if ((error as any).status)
        throw new ApiError((error as Error).message, (error as any).status);
      throw error;
    }
  }
  if (
    method !== "GET" &&
    !path.startsWith("/auth/") &&
    !path.startsWith("/local/")
  )
    await ensureCompatible();
  if (
    method === "POST" &&
    path === "/jobs" &&
    site.mode === "server" &&
    site.policy
  ) {
    const kind = (body as { kind: string }).kind;
    const scope = site.policy.ai_scopes[kind] || "本次功能所需资料";
    if (
      !window.confirm(
        "本次AI请求将由服务器发送给你配置的AI提供方：\n" +
          scope +
          "\n提供方：" +
          (document
            .querySelector("[data-ai-provider]")
            ?.getAttribute("data-ai-provider") || "个人设置中的服务地址") +
          "\n结果需要人工确认，是否继续？",
      )
    )
      throw new Error("已取消，未发起AI请求");
    const consent = await fetch("/api/account/ai-consent", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version: site.policy.version }),
    });
    if (!consent.ok)
      throw new ApiError("请先接受当前隐私说明或重新登录", consent.status);
  }
  const init: RequestInit = {
    method,
    signal,
    credentials: "same-origin",
    headers: {
      ...authHeader(),
      ...(version ? { "x-fittrack-record-version": version } : {}),
      ...(method === "GET" ? { "x-fittrack-versions": "1" } : {}),
    },
  };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.headers = { ...init.headers, "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  let response: Response;
  try {
    response = await fetch(apiOrigin() + "/api" + path, init);
  } catch {
    throw new Error(
      "网络连接失败。未收到服务器保存确认，请联网后核对记录；AI请求不会自动重发。",
    );
  }
  if (!response.ok) {
    let message = `请求失败 (${response.status})`;
    try {
      const error: { detail?: string } = await response.json();
      message = error.detail || message;
    } catch {
      /* retain HTTP error */
    }
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  const value = await response.json();
  signal?.throwIfAborted();
  if (value?._record_versions) {
    setRecordVersions(value._record_versions);
    delete value._record_versions;
  }
  if (path === "/workout-templates" && Array.isArray(value))
    for (const item of value) {
      if (item._record_version) {
        versions["/workout-templates/" + item.id] = item._record_version;
        delete item._record_version;
      }
    }
  return value as T;
}
export const api = {
  get: <T>(path: string, signal?: AbortSignal) =>
    request<T>("GET", path, undefined, undefined, signal),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  put: <T>(path: string, body: unknown, version?: string) =>
    request<T>("PUT", path, body, version),
  delete: (path: string) => request<void>("DELETE", path),
};
export const imageUrl = (id: string, thumb = false) =>
  `${apiOrigin()}/api/images/${id}${thumb ? "?thumb=true" : ""}`;
