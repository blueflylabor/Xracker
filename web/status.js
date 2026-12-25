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

  async function check() {
    try {
      const [health, task] = await Promise.all([
        nativeFetch("/api/health", { cache: "no-store" }).then(r => r.ok ? r.json() : null),
        nativeFetch("/api/sync-status", { cache: "no-store" }).then(r => r.ok ? r.json() : {})
      ]);
      const online = Boolean(health?.online);
      const cache = health?.archive_cache || {};
      const busy = Boolean(task.running || task.busy || task.active);
      const active = busy || pending > 0 || cache.active > 0;
      indicator.className = `service-indicator ${online ? (active ? "working" : "online") : "offline"}`;
      const name = task.task_name || task.current_task || task.task || task.message || "";
      indicator.querySelector(".service-label").textContent = !online ? "服务离线" : busy ? `正在工作${name ? ` · ${name}` : ""}` : pending ? "正在读取本地归档" : cache.active > 0 ? `正在构建分页属性 ${cache.ready}/${cache.total}` : `服务在线 · 分页属性 ${cache.ready || 0}/${cache.total || 0}`;
    } catch {
      indicator.className = "service-indicator offline";
      indicator.querySelector(".service-label").textContent = "服务连接中断";
    }
  }
  check();
  setInterval(check, 5000);
})();
