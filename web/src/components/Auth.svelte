<script lang="ts">
  import {
    ArrowRight,
    Leaf,
    LockKeyhole,
    Utensils,
    Dumbbell,
    ChartNoAxesCombined,
    LoaderCircle,
  } from "@lucide/svelte";
  import { api } from "../lib/api";
  import { site } from "../lib/site.svelte";
  import { init, app, notify } from "../lib/state.svelte";
  let registering = $state(false),
    recovering = $state(false),
    username = $state(""),
    password = $state(""),
    invitation = $state(""),
    recoveryCode = $state(""),
    accepted = $state(false),
    pending = $state(false);
  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (pending) return;
    pending = true;
    try {
      if (recovering) {
        await api.post("/auth/recover", {
          username,
          password,
          recovery_code: recoveryCode,
        });
        recovering = false;
        recoveryCode = "";
        password = "";
        notify("密码已重置，请登录并生成新的恢复码");
        return;
      }
      if (registering && site.mode === "server")
        await api.post("/auth/invitation", {
          username,
          password,
          invitation,
          policy_version: site.policy?.version,
        });
      else
        await api.post(`/auth/${registering ? "register" : "login"}`, {
          username,
          password,
        });
      password = "";
      invitation = "";
      await init();
    } catch (e) {
      notify(e instanceof Error ? e.message : "登录失败", true);
    } finally {
      pending = false;
    }
  }
</script>

<main class="auth-layout">
  <section class="auth-story">
    <div class="brand">
      <span class="brand-mark"><Leaf size={22} /></span><span
        >Balance</span
      >
    </div>
    <div class="auth-copy">
      <div class="sculpture" aria-hidden="true">
        {#each ["#ff566b","#b6fa47","#40d9ff"] as color,i}
          <div style:--tone={color} style:--index={i}></div>
        {/each}
      </div>
      <h1>找到你的节奏。</h1>
      <div class="auth-features"><span><Utensils size={17}/>饮食</span><span><Dumbbell size={17}/>训练</span><span><ChartNoAxesCombined size={17}/>趋势</span></div>
    </div>
    <div class="auth-footnote">
      {site.mode === "server"
        ? "同一账号，PC与手机访问同一份记录。"
        : "你的记录，保存在这台电脑。"}
    </div>
  </section>
  <section class="auth-form">
    <div class="auth-form-inner">
      <span class="eyebrow">BALANCE</span>
      <h2>
        {recovering
          ? "恢复账号"
          : registering
            ? "创建账号"
            : "欢迎回来"}
      </h2>
      <p class="muted">
        {recovering
          ? "使用已保存的一次性恢复码重置密码。"
          : registering && site.mode === "server"
            ? "小范围邀请使用，健康资料保存在服务器。"
            : "登录以查看你的健康记录。"}
      </p>
      <form onsubmit={submit} aria-busy={pending}>
        <label
          >用户名<input
            autocomplete="username"
            bind:value={username}
            minlength="2"
            maxlength="40"
            required
            placeholder="用户名"
          /></label
        ><label
          >{recovering ? "新密码" : "密码"}<input
            type="password"
            autocomplete={registering || recovering
              ? "new-password"
              : "current-password"}
            bind:value={password}
            minlength="8"
            maxlength="128"
            required
            placeholder="至少 8 个字符"
          /></label
        >
        {#if registering && site.mode === "server"}<label
            >邀请代码<input
              bind:value={invitation}
              autocomplete="off"
              required
              maxlength="100"
            /></label
          >
          <details>
            <summary>隐私与使用说明</summary
            >{#each site.policy?.paragraphs || [] as paragraph}<p>
                {paragraph}
              </p>{/each}
          </details>
          <label class="remember-key"
            ><input
              type="checkbox"
              bind:checked={accepted}
              required
            />我已阅读并接受上述说明</label
          >{/if}
        {#if recovering}<label
            >一次性恢复码<input
              type="password"
              autocomplete="off"
              bind:value={recoveryCode}
              required
              maxlength="100"
            /></label
          >{/if}
        <button
          class="primary full"
          disabled={pending ||
            (registering && site.mode === "server" && !accepted)}
          >{#if pending}<LoaderCircle
              size={18}
              class="spin"
            />处理中…{:else}{recovering
              ? "重置密码"
              : registering
                ? "创建账号"
                : "登录"}<ArrowRight size={18} />{/if}</button
        >
      </form>
      <div class="auth-switch">
        <button
          class="text-button" disabled={pending}
          onclick={() => {
            registering = !registering;
            recovering = false;
            app.notice = "";
          }}
          >{registering || recovering
            ? "返回登录"
            : site.mode === "server"
              ? "使用邀请注册"
              : "创建账号"}</button
        >{#if site.mode === "server" && !registering}<button
            class="text-button" disabled={pending}
            onclick={() => (recovering = !recovering)}
            >{recovering ? "返回登录" : "使用恢复码"}</button
          >{/if}
      </div>
      <p class="secure-note">
        <LockKeyhole size={15} />{site.mode === "server"
          ? "私密空间 · 邀请制"
          : "独立账号 · 本地存储 · 在线 AI 辅助"}
      </p>
    </div>
  </section>
</main>
