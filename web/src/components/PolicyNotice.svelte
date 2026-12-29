<script lang="ts">
  import { site } from "../lib/site.svelte";
  import { api } from "../lib/api";
  import { init, notify, logout } from "../lib/state.svelte";
  let checked = $state(false),
    busy = $state(false);
  async function accept() {
    busy = true;
    try {
      await api.post("/account/accept", { version: site.policy!.version });
      site.accepted = true;
      await init();
    } catch (e) {
      notify(e instanceof Error ? e.message : "无法保存确认", true);
    } finally {
      busy = false;
    }
  }
</script>

<main class="policy-page">
  <section class="panel">
    <h2>{site.policy?.title}</h2>
    {#each site.policy?.paragraphs || [] as text}<p>{text}</p>{/each}<label
      class="remember-key"
      ><input
        type="checkbox"
        bind:checked
      />我已阅读并理解数据保存、AI传输与导出删除方式</label
    >
    <div class="form-actions">
      <button
        class="primary"
        disabled={!checked || busy}
        onclick={() => void accept()}>接受并继续</button
      ><button class="secondary" onclick={() => void logout()}>退出登录</button>
    </div>
  </section>
</main>
