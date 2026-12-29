<script lang="ts">
  import { onMount } from "svelte";
  import { api } from "../lib/api";
  import { site } from "../lib/site.svelte";
  import { app, logout, notify } from "../lib/state.svelte";
  let account = $state<any>(null),
    error = $state(""),
    busy = $state(false),
    password = $state(""),
    newPassword = $state(""),
    recovery = $state(""),
    invitation = $state(""),
    deletion = $state("");
  async function load() {
    account = await api.get("/account");
  }
  onMount(() => {
    void load().catch((e) => (error = e.message));
  });
  async function run(work: () => Promise<void>) {
    busy = true;
    error = "";
    try {
      await work();
    } catch (e) {
      error = e instanceof Error ? e.message : "操作失败";
    } finally {
      busy = false;
    }
  }
  async function endSession() {
    // Password changes already revoked the cookie server-side.
    location.reload();
  }
</script>

<section class="panel storage-panel">
  <div class="section-heading">
    <h3>服务器账号与数据保护</h3>
    <span class="badge">当前账号独立空间</span>
  </div>
  {#if error}<p class="goal-error" role="alert">{error}</p>{/if}
  {#if account}<p>
      已用 {(account.quota.used_bytes / 1048576).toFixed(1)} MiB / {(
        account.quota.limit_bytes / 1073741824
      ).toFixed(1)} GiB · AI 每日上限 {account.quota.ai_daily_limit} 次
    </p>
    <p class="info-note">
      独立备份：{account.backup.status === "ok"
        ? "最近成功于 " +
          new Date(account.backup.last_success * 1000).toLocaleString("zh-CN")
        : account.backup.message ||
          "尚未配置独立备份目标"}。清除浏览器数据不删除服务器记录。
    </p>{/if}
  <details>
    <summary>隐私与使用说明（{site.policy?.version}）</summary
    >{#each site.policy?.paragraphs || [] as text}<p>{text}</p>{/each}
  </details>
  <label
    >当前密码<input
      type="password"
      autocomplete="current-password"
      bind:value={password}
    /></label
  >
  <div class="form-actions">
    <button
      class="secondary"
      disabled={busy || password.length < 8}
      onclick={() =>
        void run(async () => {
          const r = await api.post<{ recovery_code: string }>(
            "/account/recovery",
            { password },
          );
          recovery = r.recovery_code;
          password = "";
        })}>生成一次性恢复码</button
    ><button
      class="secondary"
      disabled={busy || password.length < 8}
      onclick={() =>
        void run(async () => {
          await api.post("/account/logout-all", { password });
          await endSession();
        })}>退出所有设备</button
    >
  </div>
  {#if recovery}<p class="info-note">
      恢复码只显示本次，请保存到离线密码管理器。新生成会替换旧码；使用后失效，不包含在健康ZIP中。
    </p>
    <code class="secret-once">{recovery}</code><button
      class="text-button"
      onclick={() => (recovery = "")}>已保存，隐藏</button
    >{/if}
  <form
    onsubmit={(e) => {
      e.preventDefault();
      void run(async () => {
        await api.post("/account/password", {
          password,
          new_password: newPassword,
        });
        await endSession();
      });
    }}
  >
    <label
      >新密码<input
        type="password"
        autocomplete="new-password"
        minlength="8"
        maxlength="128"
        bind:value={newPassword}
      /></label
    ><button
      class="secondary"
      disabled={busy || password.length < 8 || newPassword.length < 8}
      >修改密码并退出所有设备</button
    >
  </form>
  {#if app.user?.is_admin}<div class="storage-section">
      <h4>邀请新用户</h4>
      <p class="small muted">
        48小时有效，一次性使用。邀请用户只能访问自己的资料。
      </p>
      <button
        class="secondary"
        disabled={busy}
        onclick={() =>
          void run(async () => {
            invitation = (
              await api.post<{ invitation: string }>("/admin/invitations")
            ).invitation;
          })}>生成邀请</button
      >{#if invitation}<code class="secret-once">{invitation}</code>{/if}
    </div>{/if}
  <details class="storage-section">
    <summary>删除账号及在线健康资料</summary>
    <p>
      先导出个人健康ZIP。删除包含照片、任务、个人Key和保留档案，不可从网页撤销；独立备份副本最长35天轮换到期。最后一个管理员无法在线删除。
    </p>
    <label
      >填写 DELETE 确认<input bind:value={deletion} autocomplete="off" /></label
    ><button
      class="secondary danger"
      disabled={busy || deletion !== "DELETE" || password.length < 8}
      onclick={() =>
        void run(async () => {
          if (!confirm("永久删除当前账号及在线资料？请先导出备份。")) return;
          await api.post("/account/delete", {
            password,
            confirmation: deletion,
          });
          await endSession();
        })}>删除我的账号</button
    >
  </details>
</section>
