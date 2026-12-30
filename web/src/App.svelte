<script lang="ts">
  import { isMobile, mobileConnection, syncConnected } from "./lib/mobile";
  import { refresh } from "./lib/state.svelte";
  import { onMount } from "svelte";
  import {
    Leaf,
    LayoutDashboard,
    Scale,
    Utensils,
    Dumbbell,
    ChartNoAxesCombined,
    Settings as SettingsIcon,
    LogOut,
    ChevronLeft,
    ChevronRight,
    Menu,
    X,
    ArrowUpRight,
    LoaderCircle,
    ShieldCheck,
  } from "@lucide/svelte";
  import PolicyNotice from "./components/PolicyNotice.svelte";
  import { site } from "./lib/site.svelte";
  import Auth from "./components/Auth.svelte";
  import Dashboard from "./pages/Dashboard.svelte";
  import Body from "./pages/Body.svelte";
  import {
    app,
    init,
    logout,
    navigate,
    selectDate,
    shiftDate,
    notify,
  } from "./lib/state.svelte";
  import type { Page } from "./lib/types";
  import { compatibility, checkVersion } from "./lib/compatibility.svelte";
  const pages = {
    meals: () => import("./pages/Meals.svelte"),
    training: () => import("./pages/Training.svelte"),
    trends: () => import("./pages/Trends.svelte"),
    settings: () => import("./pages/Settings.svelte"),
  };
  let pageAttempt = $state(0);
  const navigation = [
    { id: "dashboard" as Page, label: "今日概览", icon: LayoutDashboard },
    { id: "body" as Page, label: "身体记录", icon: Scale },
    { id: "meals" as Page, label: "饮食记录", icon: Utensils },
    { id: "training" as Page, label: "训练与排期", icon: Dumbbell },
    { id: "trends" as Page, label: "趋势分析", icon: ChartNoAxesCombined },
    { id: "settings" as Page, label: "个人设置", icon: SettingsIcon },
  ];
  let current = $derived(navigation.find((item) => item.id === app.page)!);
  let dateLabel = $derived(
    app.date
      ? new Date(app.date + "T12:00:00+08:00").toLocaleDateString("zh-CN", {
          weekday: "long",
          month: "long",
          day: "numeric",
          timeZone: "Asia/Shanghai",
        })
      : "",
  );
  onMount(() => {
    void init();
    void checkVersion();
    const timer = setInterval(() => {
      if (!document.hidden) void checkVersion();
    }, 30000);
    const onFocus = () => {
      void checkVersion();
      void syncConnected();
    };
    const onLocalChange = () => {
      if (isMobile) void refresh().catch(() => {});
    };
    const syncTimer = isMobile
      ? setInterval(() => {
          void syncConnected();
        }, 30000)
      : undefined;
    if (isMobile) {
      window.addEventListener("fittrack-local-change", onLocalChange);
      window.addEventListener("online", onFocus);
    }
    window.addEventListener("focus", onFocus);
    return () => {
      clearInterval(timer);
      clearInterval(syncTimer);
      window.removeEventListener("fittrack-local-change", onLocalChange);
      window.removeEventListener("online", onFocus);
      window.removeEventListener("focus", onFocus);
    };
  });
  async function changeDate(day: string) {
    try {
      await selectDate(day);
    } catch (error) {
      notify(error instanceof Error ? error.message : "读取失败", true);
    }
  }
</script>

{#if app.loading}<div class="startup">
    <span class="brand-mark"><Leaf size={25} /></span>
    <h2>Balance</h2>
    <LoaderCircle size={23} class="spin" />
  </div>{:else if !app.user}<Auth
  />{:else if site.mode === "server" && !site.accepted}<PolicyNotice
  />{:else}<div class="app-shell" class:menu-open={app.menuOpen}>
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark"><Leaf size={23} /></span><span
          >Balance</span
        >
      </div>
      <span class="nav-caption">概览与记录</span>
      <nav aria-label="主导航">
        {#each navigation as item}<button
            class:active={app.page === item.id}
            onclick={() => navigate(item.id)}
            aria-current={app.page === item.id ? "page" : undefined}
            ><item.icon size={19} /><span>{item.label}</span
            >{#if app.page === item.id}<i></i>{/if}</button
          >{/each}
      </nav>
      <div class="sidebar-bottom">
        <div class="account-avatar">
          {app.user.username.slice(0, 1).toUpperCase()}
        </div>
        <div>
          <strong>{app.user.username}</strong><span
            >{app.user.is_admin
              ? app.runtime?.mode === "server"
                ? "管理员"
                : "本机管理员"
              : "独立账号"}</span
          >
        </div>
        <button
          class="icon-button"
          aria-label="退出登录"
          onclick={() => void logout()}><LogOut size={17} /></button
        >
      </div>
    </aside>
    {#if app.menuOpen}<button
        class="mobile-scrim"
        aria-label="收起导航"
        onclick={() => (app.menuOpen = false)}
      ></button>{/if}
    <div class="main-shell">
      <header class="topbar">
        <div class="topbar-title">
          <button
            class="icon-button menu-toggle"
            aria-label="打开导航"
            aria-expanded={app.menuOpen}
            onclick={() => (app.menuOpen = !app.menuOpen)}
            ><Menu size={21} /></button
          ><span>{current.label}</span><span class="topbar-divider"></span><span
            class="topbar-subtitle">{dateLabel}</span
          >
        </div>
        <div class="date-control">
          <button
            class="icon-button"
            aria-label="前一天"
            onclick={() => void changeDate(shiftDate(app.date, -1))}
            ><ChevronLeft size={16} /></button
          ><input
            type="date"
            aria-label="记录日期"
            value={app.date}
            onchange={(event) => {
              if (event.currentTarget.value)
                void changeDate(event.currentTarget.value);
            }}
          /><button
            class="icon-button"
            aria-label="后一天"
            onclick={() => void changeDate(shiftDate(app.date, 1))}
            ><ChevronRight size={16} /></button
          >{#if app.date !== app.today}<button
              class="text-button"
              onclick={() => void changeDate(app.today)}>今天</button
            >{/if}
        </div>
      </header>
      <main class="main-content">
        {#if compatibility.updateAvailable}<div
            class="version-alert"
            role="status"
          >
            <strong>有新版本可用</strong>
            <p>请先保存当前表单，再刷新加载新界面。未提交内容不会自动发送。</p>
            <button
              class="secondary"
              onclick={() => {
                if (confirm("已保存当前表单？刷新会丢弃未保存输入。"))
                  location.reload();
              }}>刷新版本</button
            >
          </div>{/if}
        {#if compatibility.message}<div class="version-alert" role="alert">
            <strong>后台需要更新</strong>
            <p>{compatibility.message}</p>
            <button class="secondary" onclick={() => void checkVersion()}
              >重新检查版本</button
            >
          </div>{/if}
        {#if !app.profile && app.page !== "settings"}<div class="setup-banner">
            <span>填写身体资料，开始计算你的消耗与目标。</span><button
              class="text-button"
              onclick={() => navigate("settings")}
              >去填写<ArrowUpRight size={16} /></button
            >
          </div>{/if}
        {#if app.page !== "training" && app.dayError}
          <div class="goal-error" role="alert">
            {app.dayError}
            <button class="text-button" disabled={app.dayLoading} onclick={() => void changeDate(app.date)}>
              {app.dayLoading ? "正在重试…" : "重试当天记录"}
            </button>
          </div>
        {:else if app.page !== "training" && app.dayLoading && !app.day}
          <p class="info-note" role="status">正在加载 {app.date} 的记录…</p>
        {/if}
        {#if app.trendsError}
          <div class="goal-error" role="alert">
            当天记录已加载，趋势暂时无法读取。
            <button class="text-button" onclick={() => void changeDate(app.date)}>重新加载</button>
          </div>
        {/if}
        {#key app.page}
          {#if app.page === "dashboard"}
            <Dashboard />
          {:else if app.page === "body"}
            <Body />
          {:else}
            {#key pageAttempt}
              {#await pages[app.page]()}
                <p class="info-note" role="status">正在打开{current.label}…</p>
              {:then module}
                <module.default />
              {:catch}
                <div class="goal-error" role="alert">
                  页面加载失败，请检查网络。
                  <button class="text-button" onclick={() => pageAttempt++}>重试</button>
                </div>
              {/await}
            {/key}
          {/if}
        {/key}
        <footer class="app-footer">
          <span
            ><ShieldCheck size={13} />{isMobile
              ? mobileConnection()
                ? "服务器与本机副本"
                : "记录保存在手机"
              : app.runtime?.mode === "server"
                ? "记录保存在服务器"
                : "记录保存在本机"}</span
          ><span
            >Balance {compatibility.version
              ? `v${compatibility.version}`
              : ""} <i> / </i> 消耗与食物热量均为估计</span
          >
        </footer>
      </main>
    </div>
    <nav class="mobile-bottom-nav" aria-label="手机主导航">
      {#each navigation as item}<button
          class:active={app.page === item.id}
          aria-current={app.page === item.id ? "page" : undefined}
          onclick={() => navigate(item.id)}
          ><item.icon size={20} /><span>{item.id === "settings" ? "设置" : item.label.slice(0,2)}</span></button
        >{/each}
    </nav>
  </div>{/if}
{#if app.notice}<div class="toast" class:error={app.noticeError} role="status">
    <span>{app.notice}</span><button
      class="icon-button"
      aria-label="关闭提示"
      onclick={() => (app.notice = "")}><X size={16} /></button
    >
  </div>{/if}
