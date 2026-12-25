(() => {
  const indicator = document.createElement("div");
  indicator.className = "service-indicator checking";
  indicator.innerHTML = '<span class="service-dot"></span><span class="service-label">正在连接服务</span><span class="service-progress"></span>';
  indicator.setAttribute("role", "status");
  const sidebarHeading = document.querySelector(".sidebar h2");
  if (sidebarHeading) sidebarHeading.insertAdjacentElement("afterend", indicator);
  else document.body.prepend(indicator);

  let pending = 0;
  const activeButtons = new Set();
  const nativeFetch = window.fetch.bind(window);
  document.addEventListener("click", event => {
    const button = event.target.closest?.("button");
    if (!button || button.disabled) return;
    activeButtons.add(button);
    button.classList.add("action-running");
  }, true);
  window.fetch = async (...args) => {
    pending++;
    indicator.classList.add("working");
    try { return await nativeFetch(...args); }
    finally {
      pending = Math.max(0, pending - 1);
      if (!pending) {
        indicator.classList.remove("working");
        for (const button of activeButtons) button.classList.remove("action-running");
        activeButtons.clear();
      }
    }
  };

  let archiveRevision = 0;
  async function check() {
    try {
      const [health, task] = await Promise.all([
        nativeFetch("/api/health", { cache: "no-store" }).then(r => r.ok ? r.json() : null),
        nativeFetch("/api/sync-status", { cache: "no-store" }).then(r => r.ok ? r.json() : {})
      ]);
      const online = Boolean(health?.online);
      const cache = health?.archive_cache || {};
      if (!cache.active && !cache.paused && cache.revision && cache.revision !== archiveRevision) {
        archiveRevision = cache.revision;
        document.dispatchEvent(new Event("archive-ready"));
      }
      const busy = Boolean(task.running || task.busy || task.active);
      const active = busy || pending > 0 || cache.active > 0 || cache.paused;
      indicator.className = `service-indicator ${online ? (active ? "working" : "online") : "offline"}`;
      const name = task.task_name || task.current_task || task.task || task.message || "";
      const label = indicator.querySelector(".service-label");
      if (!online) label.textContent = "服务离线";
      else if (busy) label.textContent = `正在工作${name ? ` · ${name}` : ""}`;
      else if (cache.paused) label.textContent = "同步完成后继续准备分页";
      else if (pending) label.textContent = "正在读取本地归档";
      else if (cache.active) label.textContent = `正在构建分页属性 ${cache.ready}/${cache.total}`;
      else if (cache.failed) label.textContent = `${cache.failed} 个账号等待重试`;
      else label.textContent = `服务在线 · 分页属性 ${cache.ready || 0}/${cache.total || 0}`;
    } catch {
      indicator.className = "service-indicator offline";
      indicator.querySelector(".service-label").textContent = "服务连接中断";
    }
  }
  check();
  setInterval(check, 5000);
})();
