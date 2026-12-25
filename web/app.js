let allItems = [];
let threadReplies = {};
let byId = {};
let diskMediaCount = 0;
let diskJsonCount = 0;
let currentView = "tweets";
let currentUser = "";
let userLoadSequence = 0;
let wasRunning = false;
let pollTimer = null;
let lbGallery = [];
let lbIndex = 0;
let lastScheduleData = null;
let countdownTimer = null;
let allProfiles = [];
let profileFilter = "all";
let visibleItemLimit = 40;
const pageSizeKey = "archive-page-size";
let pageSize = [20, 40, 80, 100].includes(Number(localStorage.getItem(pageSizeKey))) ? Number(localStorage.getItem(pageSizeKey)) : 40;
let globalSearchTimer = null;
let globalSearchActive = false;
let globalSearchSequence = 0;
let globalSearchTotal = 0;
let userTotalItems = 0;

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, m => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[m]));
}

function showToast(msg, isErr = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.style.background = isErr ? "#f4212e" : "#1d9bf0";
  el.style.display = "block";
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.style.display = "none"; }, 3200);
}

let mediaVideoObserver;

function observeMediaVideos(root = document) {
  mediaVideoObserver?.disconnect();
  const videos = root.querySelectorAll("video[data-preview-video]");
  if (!videos.length) return;
  videos.forEach(video => {
    const fitFrame = () => {
      if (!video.videoWidth || !video.videoHeight) return;
      const ratio = video.videoWidth / video.videoHeight;
      const isGallery = video.closest(".gallery-video-tile");
      const maxHeight = isGallery ? 340 : 640;
      const frame = isGallery || video.closest(".video-frame");
      if (!frame) return;
      frame.style.setProperty("--video-fit-width", `${Math.round(maxHeight * ratio)}px`);
      if (!isGallery) frame.style.aspectRatio = `${video.videoWidth} / ${video.videoHeight}`;
    };
    video.addEventListener("loadedmetadata", fitFrame, { once: true });
    if (video.readyState >= 1) fitFrame();
  });
  if (!("IntersectionObserver" in window)) {
    videos.forEach(video => { video.preload = "metadata"; });
    return;
  }
  if (!mediaVideoObserver) {
    mediaVideoObserver = new IntersectionObserver(entries => {
      for (const entry of entries) {
        const video = entry.target;
        if (entry.isIntersecting) {
          video.preload = "auto";
          if (!video.dataset.previewAttempted) {
            video.dataset.previewAttempted = "1";
            video.play().catch(() => {});
          }
        } else {
          video.pause();
        }
      }
    }, { rootMargin: "160px 0px", threshold: 0.15 });
  }
  videos.forEach(video => mediaVideoObserver.observe(video));
}

function renderMedia(media, stopProp) {
  if (!media || !media.length) return "";
  const cls = media.length === 1 ? "one" : "many";
  const stop = stopProp ? "event.stopPropagation();" : "";
  const urls = media.filter(m => !m.is_video).map(m => m.url);
  return `<div class="media-grid ${cls}">` + media.map(m => {
    if (m.is_video) {
      return `<div class="media-frame video-frame"><video controls playsinline muted preload="metadata" data-preview-video src="${esc(m.url)}" onclick="${stop}" onplay="this.closest('.video-frame').classList.add('is-playing')" onpause="this.closest('.video-frame').classList.remove('is-playing')" onerror="this.closest('.media-frame').classList.add('media-failed')"></video><span class="media-type-badge">VIDEO</span><span class="video-preview-mark" aria-hidden="true">▶</span></div>`;
    }
    const idx = urls.indexOf(m.url);
    const listJson = esc(JSON.stringify(urls));
    return `<div class="media-frame"><img loading="lazy" decoding="async" src="${esc(m.url)}" alt="${esc(m.name)}" onclick="${stop}openImg('${esc(m.url)}', ${listJson}, ${idx})" onerror="this.closest('.media-frame').classList.add('media-failed')" /></div>`;
  }).join("") + `</div>`;
}

function renderMetrics(item) {
  const parts = [];
  if (item.reply_count != null) parts.push(`💬 ${item.reply_count}`);
  if (item.retweet_count != null) parts.push(`🔁 ${item.retweet_count}`);
  if (item.favorite_count != null) parts.push(`❤️ ${item.favorite_count}`);
  if (item.view_count != null) parts.push(`👁️ ${item.view_count}`);
  return parts.length ? `<div class="metrics">${parts.map(p => `<span>${p}</span>`).join("")}</div>` : "";
}

function renderItemCard(item, opts = {}) {
  const rCount = threadReplies[item.tweet_id]?.length;
  const replyTargetText = item.reply_to_user
    ? `↩ 回复 @${esc(item.reply_to_user)}${item.parent_tweet_id ? ` (#${esc(item.parent_tweet_id)})` : ""}`
    : (item.parent_tweet_id ? `↩ 回复 #${esc(item.parent_tweet_id)}` : "");
  const replyLine = replyTargetText ? `<div class="reply-target">${replyTargetText}</div>` : "";
  const initial = (item.nick || item.handle || "?").slice(0, 1).toUpperCase();
  const footer = opts.showReplyHint
    ? `<div class="footer-hint">点击查看详情与对话链${rCount ? `（共 ${rCount} 条关联回复）` : ""}</div>`
    : `<div class="footer-hint" style="color:var(--muted);">文件: content/${esc(item.rel_file)}</div>`;

  return `
    <article class="row ${opts.clickable ? "" : "no-click"}" ${opts.clickable ? `onclick="openDetail('${esc(item.id)}')"` : ""}>
      <div class="avatar">${esc(initial)}</div>
      <div class="row-body">
        <div class="meta">
          <span class="nick">${esc(item.nick)}</span>
          <span class="handle">@${esc(item.handle)}</span>
          ${item.archive_user ? `<span class="pill">归档账号 @${esc(item.archive_user)}</span>` : ""}
          <span class="date">· ${esc(item.date)}</span>
          ${item.is_comment ? `<span class="pill">comments/${esc(item.folder_speaker)}</span>` : ""}
        </div>
        ${replyLine}
        ${item.content ? `<div class="text">${esc(item.content)}</div>` : ""}
        ${renderMedia(item.media, opts.clickable)}
        ${renderMetrics(item)}
        ${footer}
      </div>
    </article>
  `;
}

const conversationLoads = new Map();
let activeDetailId = null;

function renderDetail(itemId) {
  activeDetailId = itemId;
  document.getElementById("backBtn").style.display = "inline-block";
  document.getElementById("navTabs").style.display = "none";
  document.getElementById("filterBar").style.display = "none";

  const target = byId[itemId];
  const box = document.getElementById("content");
  if (!target) {
    box.innerHTML = `<div class="row no-click">未找到该推文</div>`;
    return;
  }

  const load = conversationLoads.get(target.tweet_id);
  const chainReplies = target.tweet_id ? (load?.replies || threadReplies[target.tweet_id] || []) : [];
  let html = `<div class="detail-replies-title">对话回复流（同颜色为同一条回复链，按 1 → 2 → 3 → 4 递增 · 共 ${chainReplies.length} 条）</div>`;

  if (!chainReplies.length) {
    html += `<div class="row no-click" style="color:var(--muted);">${load?.error ? esc(load.error) : load?.pending ? "正在加载回复…" : "这条推文下暂无归档回复"}</div>`;
  } else {
    html += chainReplies.map(r => {
      const color = r.chain_color || "#1d9bf0";
      const step = r.chain_step || 1;
      const toWho = r.reply_target_handle ? `@${esc(r.reply_target_handle)}` : "";
      return `
        <div class="flat-reply-card" style="border-left-color:${esc(color)};">
          <div class="meta">
            <span class="step-badge" style="background:${esc(color)};">${step}</span>
            <span class="nick">${esc(r.nick)}</span>
            <span class="handle">@${esc(r.handle)}</span>
            ${toWho ? `<span class="chain-arrow" style="color:${esc(color)};">→ 回复 ${toWho}</span>` : ""}
            <span class="date">· ${esc(r.date)}</span>
            ${r.is_comment ? `<span class="pill">comments/${esc(r.folder_speaker)}</span>` : ""}
          </div>
          ${r.content ? `<div class="text">${esc(r.content)}</div>` : ""}
          ${renderMedia(r.media, false)}
          ${renderMetrics(r)}
          <div class="footer-hint" style="color:var(--muted);">content/${esc(r.rel_file)}</div>
        </div>
      `;
    }).join("");
  }
  if (target.tweet_id && !load) {
    conversationLoads.set(target.tweet_id, { pending: true });
    if (!chainReplies.length) html = html.replace("这条推文下暂无归档回复", "正在加载回复…");
    const sequence = userLoadSequence;
    fetch("/api/conversation", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tweet_id: target.tweet_id, handle: target.handle,
        local_only: Boolean(chainReplies.length) || !(Number(target.reply_count) > 0) }) })
      .then(async res => { const data = await res.json(); if (!res.ok) throw new Error(data.error || "加载回复失败"); return data; })
      .then(data => {
        if (sequence === userLoadSequence) conversationLoads.set(target.tweet_id, {
          replies: data.replies?.length >= chainReplies.length ? data.replies : chainReplies
        });
      })
      .catch(error => {
        if (sequence === userLoadSequence) conversationLoads.set(target.tweet_id, { error: error.message });
      })
      .finally(() => { if (sequence === userLoadSequence && activeDetailId === itemId) renderDetail(itemId); });
  }
  if (!load || !box.querySelector("#detailReplies")) {
    box.innerHTML = renderItemCard(target, { clickable: false, showReplyHint: false }) +
      '<section id="detailReplies"></section>';
  }
  box.querySelector("#detailReplies").innerHTML = html;
  observeMediaVideos(box);
}

function renderList() {
  activeDetailId = null;
  document.getElementById("backBtn").style.display = "none";
  document.getElementById("navTabs").style.display = "flex";
  document.getElementById("filterBar").style.display = "flex";

  const q = document.getElementById("searchInput").value.trim().toLowerCase();
  const sortOrder = document.getElementById("sortSel").value;

  if (currentView === "profiles") {
    renderProfilesView();
    return;
  }

  let list = [];
  if (currentView === "tweets") {
    list = allItems.filter(x => !x.is_reply && !x.is_comment && (!x.id || !String(x.id).startsWith("media_")));
  } else if (currentView === "replies") {
    list = allItems.filter(x => x.is_reply || x.is_comment);
  } else if (currentView === "media") {
    list = allItems.filter(x => x.media && x.media.length > 0);
  }

  if (q && !globalSearchActive) {
    list = list.filter(x =>
      (x.content || "").toLowerCase().includes(q) ||
      (x.handle || "").toLowerCase().includes(q) ||
      (x.nick || "").toLowerCase().includes(q) ||
      (x.folder_speaker || "").toLowerCase().includes(q)
    );
  }

  const dateFrom = document.getElementById("searchFrom")?.value || "";
  const dateTo = document.getElementById("searchTo")?.value || "";
  const mediaFilter = document.getElementById("searchMedia")?.value || "";
  const kindFilter = document.getElementById("searchKind")?.value || "";
  if (dateFrom) list = list.filter(x => String(x.date || "").slice(0, 10) >= dateFrom);
  if (dateTo) list = list.filter(x => String(x.date || "").slice(0, 10) <= dateTo);
  if (mediaFilter === "media") list = list.filter(x => x.media?.length);
  if (mediaFilter === "text") list = list.filter(x => !x.media?.length);
  if (kindFilter === "post") list = list.filter(x => !x.is_reply && !x.is_comment);
  if (kindFilter === "reply") list = list.filter(x => x.is_reply || x.is_comment);

  if (sortOrder === "asc") {
    list = [...list].reverse();
  }

  const box = document.getElementById("content");
  if (!list.length) {
    const extra = (currentView === "media" && diskMediaCount === 0)
      ? `<br><span style="font-size:12px;">当前目录下检测到 JSON ${diskJsonCount} 个，但图片/视频文件为 0 个。</span>`
      : "";
    const message = archiveInfo.partial ? "当前批次暂无匹配内容" : "该分类下没有内容";
    box.innerHTML = `<div class="row no-click" style="color:var(--muted);">${message}${extra}</div>`;
    box.append(makePageFooter());
    return;
  }

  if (currentView === "media") {
    const tiles = [];
    const imgUrls = [];
    const total = list.reduce((sum, item) => sum + (item.media?.length || 0), 0);
    const pageList = list.slice(0, visibleItemLimit);
    for (const it of pageList) {
      for (const m of it.media) {
        if (!m.is_video) imgUrls.push(m.url);
      }
    }
    const imgJson = esc(JSON.stringify(imgUrls));
    for (const it of pageList) {
      for (const m of it.media) {
        if (m.is_video) {
          tiles.push(`
            <div class="gallery-tile gallery-video-tile">
              <video controls playsinline muted preload="metadata" data-preview-video src="${esc(m.url)}" aria-label="Video by @${esc(it.handle)}" onerror="this.closest('.gallery-tile').classList.add('media-failed')"></video>
              <span class="gallery-badge">▶ 视频</span>
              <div class="gallery-caption">@${esc(it.handle)} · ${esc(it.date)}</div>
            </div>
          `);
        } else {
          const idx = imgUrls.indexOf(m.url);
          tiles.push(`
            <div class="gallery-tile" onclick="openImg('${esc(m.url)}', ${imgJson}, ${idx})">
              <img loading="lazy" decoding="async" src="${esc(m.url)}" alt="${esc(m.name)}" onerror="this.closest('.gallery-tile').classList.add('media-failed')" />
              <div class="gallery-caption">@${esc(it.handle)} · ${esc(it.date)}</div>
            </div>
          `);
        }
      }
    }
    const mediaScope = globalSearchActive ? "全局归档" : `@${currentUser}`;
    box.innerHTML = `<div class="media-toolbar"><span>${esc(mediaScope)} · 本批 ${total} 个媒体</span><span>图片点开放大 · 视频可直接播放</span></div><div class="media-gallery">${tiles.join("")}</div>`;
    observeMediaVideos(box);
    box.append(makePageFooter());
    return;
  }

  const pageItems = list.slice(0, visibleItemLimit);
  box.innerHTML = pageItems.map(it => renderItemCard(it, { clickable: true, showReplyHint: true })).join("");
  observeMediaVideos(box);
  box.append(makePageFooter());
}

function hasMoreItems() {
  return globalSearchActive ? allItems.length < globalSearchTotal : allItems.length < userTotalItems || archiveInfo.partial;
}

function requestMoreItems(event) {
  const button = event.currentTarget;
  button.disabled = true;
  button.classList.add("is-loading");
  if (visibleItemLimit < allItems.length) { visibleItemLimit += pageSize; renderList(); }
  else if (globalSearchActive && hasMoreItems()) fetchGlobalBatch(allItems.length);
  else if (hasMoreItems()) fetchUserBatch(allItems.length, userLoadSequence);
}

function openDetail(id) {
  const tid = byId[id]?.tweet_id;
  if (!conversationLoads.get(tid)?.pending) conversationLoads.delete(tid);
  renderDetail(id);
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function openImg(url, gallery = null, idx = 0) {
  lbGallery = Array.isArray(gallery) && gallery.length ? gallery : [url];
  lbIndex = Math.max(0, idx);
  const lightbox = document.getElementById("lightbox");
  const image = document.getElementById("lbImg");
  lightbox.classList.add("loading");
  image.onload = () => lightbox.classList.remove("loading");
  image.onerror = () => { lightbox.classList.remove("loading"); showToast("图片读取失败", true); };
  image.src = lbGallery[lbIndex] || url;
  document.getElementById("lbPrev").style.display = lbGallery.length > 1 ? "block" : "none";
  document.getElementById("lbNext").style.display = lbGallery.length > 1 ? "block" : "none";
  document.getElementById("lbCounter").textContent = `${lbIndex + 1} / ${lbGallery.length}`;
  document.getElementById("lbCounter").style.display = lbGallery.length > 1 ? "block" : "none";
  lightbox.classList.add("open");
}

function stepLightbox(delta) {
  if (!lbGallery.length) return;
  lbIndex = (lbIndex + delta + lbGallery.length) % lbGallery.length;
  const lightbox = document.getElementById("lightbox");
  const image = document.getElementById("lbImg");
  lightbox.classList.add("loading");
  image.src = lbGallery[lbIndex];
  document.getElementById("lbCounter").textContent = `${lbIndex + 1} / ${lbGallery.length}`;
}

document.getElementById("lightbox").addEventListener("click", () => {
  document.getElementById("lightbox").classList.remove("open");
});
document.getElementById("lbClose").addEventListener("click", event => {
  event.stopPropagation();
  document.getElementById("lightbox").classList.remove("open", "loading");
});

document.addEventListener("keydown", e => {
  if (!document.getElementById("lightbox").classList.contains("open")) return;
  if (e.key === "Escape") document.getElementById("lightbox").classList.remove("open");
  if (e.key === "ArrowLeft") stepLightbox(-1);
  if (e.key === "ArrowRight") stepLightbox(1);
});

document.getElementById("backBtn").addEventListener("click", renderList);
document.getElementById("searchInput").addEventListener("input", () => { visibleItemLimit = pageSize; if (!globalSearchActive) renderList(); });
for (const id of ["searchFrom", "searchTo", "searchMedia", "searchKind"]) document.getElementById(id).addEventListener("change", () => { visibleItemLimit = pageSize; if (globalSearchActive) runGlobalSearch(); else renderList(); });
document.getElementById("searchGlobal").addEventListener("change", () => {
  globalSearchActive = document.getElementById("searchGlobal").checked;
  if (!globalSearchActive) { loadUser(currentUser); return; }
  runGlobalSearch();
});
document.getElementById("searchInput").addEventListener("input", () => {
  if (!globalSearchActive) return;
  clearTimeout(globalSearchTimer);
  globalSearchTimer = setTimeout(runGlobalSearch, 350);
});
document.getElementById("pageSize").value = String(pageSize);
document.getElementById("pageSize").addEventListener("change", event => {
  pageSize = Number(event.target.value) || 40;
  localStorage.setItem(pageSizeKey, String(pageSize));
  visibleItemLimit = pageSize;
  if (globalSearchActive) runGlobalSearch(); else loadUser(currentUser);
});
async function runGlobalSearch() {
  if (!globalSearchActive) return;
  cancelArchiveRequests();
  byId = {};
  threadReplies = {};
  const sequence = ++globalSearchSequence;
  visibleItemLimit = pageSize;
  allItems = [];
  globalSearchTotal = 0;
  await fetchGlobalBatch(0, sequence);
}
function globalSearchParams(offset) {
  const searchValue = document.getElementById("searchInput").value.trim();
  const params = new URLSearchParams({ q: searchValue.startsWith("@") ? "" : searchValue });
  if (searchValue.startsWith("@")) params.set("handle", searchValue.slice(1));
  params.set("from", document.getElementById("searchFrom").value);
  params.set("to", document.getElementById("searchTo").value);
  params.set("media", document.getElementById("searchMedia").value);
  params.set("kind", document.getElementById("searchKind").value);
  params.set("view", currentView);
  params.set("compact", "1");
  params.set("offset", String(offset));
  params.set("limit", String(pageSize));
  return params;
}
async function fetchGlobalBatch(offset, sequence = globalSearchSequence) {
  const box = document.getElementById("content");
  if (!offset) box.innerHTML = `<div class="row loading-state"><span class="loading-spinner"></span><span>正在全局检索归档…</span></div>`;
  try {
    const res = await fetch(`/api/search?${globalSearchParams(offset)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    if (!globalSearchActive || sequence !== globalSearchSequence) return;
    allItems.push(...(data.items || []));
    globalSearchTotal = data.total || 0;
    Object.assign(threadReplies, data.thread_replies);
    for (const item of data.items || []) byId[item.id] = item;
    visibleItemLimit = Math.min(allItems.length, visibleItemLimit + (offset ? pageSize : 0));
    renderList();
  } catch (error) { if (sequence === globalSearchSequence) box.innerHTML = `<div class="row">全局检索失败：${esc(error.message)}</div>`; }
}
document.getElementById("sortSel").addEventListener("change", renderList);

async function loadProfiles() {
  const res = await fetch("/api/profiles");
  const data = await res.json();
  allProfiles = data.profiles || [];
  if (currentView === "profiles") {
    renderProfilesView();
  }
}

function renderProfilesView() {
  const q = document.getElementById("searchInput").value.trim().toLowerCase();
  let list = allProfiles;

  if (profileFilter === "following") {
    list = list.filter(p => p.is_following);
  } else if (profileFilter === "archived") {
    list = list.filter(p => Boolean(p.archived_user));
  } else if (profileFilter === "changed") {
    list = list.filter(p => (p.history || []).length > 0);
  }

  if (q) {
    list = list.filter(p => {
      const c = p.current || {};
      const inCurrent =
        (c.name || "").toLowerCase().includes(q) ||
        (c.nick || "").toLowerCase().includes(q) ||
        (c.description || "").toLowerCase().includes(q) ||
        (p.note || "").toLowerCase().includes(q) ||
        (p.tags || []).join(" ").toLowerCase().includes(q) ||
        (c.linked_handles || []).join(" ").toLowerCase().includes(q);
      if (inCurrent) return true;
      return (p.history || []).some(h =>
        (h.name || "").toLowerCase().includes(q) ||
        (h.nick || "").toLowerCase().includes(q) ||
        (h.description || "").toLowerCase().includes(q)
      );
    });
  }

  const toolbar = `
    <div class="profiles-toolbar">
      <div class="profiles-toolbar-row">
        <input type="text" id="profFetchInp" placeholder="获取单个/批量名片（@用户名，不下载媒体）" />
        <button class="btn primary" style="flex:0 0 auto;" onclick="fetchProfilesOnlineUI()">仅抓名片</button>
        <button class="btn" style="flex:0 0 auto;" onclick="syncLocalProfilesUI()">从本地同步</button>
      </div>
      <div class="profiles-toolbar-row">
        <input type="text" id="profFollowingInp" placeholder="输入你的 @用户名 导入关注列表 (/following)" />
        <button class="btn warn" style="flex:0 0 auto;" onclick="importFollowingUI()">导入关注列表</button>
      </div>
      <div class="profiles-toolbar-row" style="font-size:12px;">
        <button class="btn ${profileFilter === "all" ? "primary" : ""}" style="flex:0 0 auto;" onclick="setProfileFilter('all')">全部 (${allProfiles.length})</button>
        <button class="btn ${profileFilter === "following" ? "primary" : ""}" style="flex:0 0 auto;" onclick="setProfileFilter('following')">已关注</button>
        <button class="btn ${profileFilter === "archived" ? "primary" : ""}" style="flex:0 0 auto;" onclick="setProfileFilter('archived')">已归档媒体</button>
        <button class="btn ${profileFilter === "changed" ? "primary" : ""}" style="flex:0 0 auto;" onclick="setProfileFilter('changed')">有历史变更</button>
      </div>
    </div>
  `;

  const box = document.getElementById("content");
  if (!list.length) {
    box.innerHTML = toolbar + `<div class="row no-click" style="color:var(--muted);">暂无匹配的账号档案，可点击「从本地同步」或「导入关注列表」</div>`;
    return;
  }

  const cards = list.map(p => {
    const c = p.current || {};
    const hist = p.history || [];
    const initial = (c.nick || c.name || "?").slice(0, 1).toUpperCase();
    const avatarHtml = c.profile_image
      ? `<img class="profile-avatar" src="${esc(c.profile_image)}" alt="${esc(c.name)}" onerror="this.outerHTML='<div class=\\'avatar\\'>${esc(initial)}</div>'" />`
      : `<div class="avatar">${esc(initial)}</div>`;

    const handleChips = (c.linked_handles || []).map(h =>
      `<span class="chip" onclick="jumpOrFillHandle('${esc(h)}')" title="点击搜索或填充 @${esc(h)}">关联 @${esc(h)}</span>`
    ).join("");
    const urlChips = (c.linked_urls || []).map(u =>
      `<a class="chip" href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(u.replace(/^https?:\/\//, "").slice(0, 36))}</a>`
    ).join("");

    const histHtml = hist.length ? `
      <details class="hist-details">
        <summary>历史变更记录（${hist.length} 条旧版本：保留曾用名/旧简介/旧头像）</summary>
        ${hist.map(h => `
          <div class="hist-item">
            <div><strong>${esc(h.nick || "")}</strong> @${esc(h.name || "")} · <span style="color:var(--muted);">${esc((h.recorded_at || "").slice(0, 19).replace("T", " "))}</span></div>
            ${h.description ? `<div style="margin-top:4px;white-space:pre-wrap;">${esc(h.description)}</div>` : ""}
          </div>
        `).join("")}
      </details>
    ` : "";

    const actionBtns = `
      <div class="btn-row" style="margin-top:8px;">
        ${p.archived_user
          ? `<button class="btn primary" style="flex:0 0 auto;" onclick="openUserTimeline('${esc(p.archived_user)}')">查看本地归档</button>`
          : `<button class="btn" style="flex:0 0 auto;" onclick="quickFetchUser('${esc(c.name)}')">抓取该账号媒体</button>`}
        <a class="btn" style="flex:0 0 auto;text-decoration:none;text-align:center;" href="${esc(c.homepage_url || `https://x.com/${c.name}`)}" target="_blank" rel="noopener noreferrer">打开 X 主页</a>
      </div>
    `;

    return `
      <article class="profile-card">
        ${avatarHtml}
        <div class="row-body">
          <div class="meta">
            <span class="nick">${esc(c.nick || c.name)}</span>
            <span class="handle">@${esc(c.name)}</span>
            ${p.is_following ? `<span class="pill" style="background:#00ba7c22;color:#00ba7c;">关注中</span>` : ""}
            ${p.archived_user ? `<span class="pill">已归档</span>` : ""}
            ${hist.length ? `<span class="pill" style="background:#ff7a0022;color:#ff7a00;">变更 ${hist.length}</span>` : ""}
          </div>
          ${c.description ? `<div class="text" style="font-size:14px;">${esc(c.description)}</div>` : ""}
          <div class="metrics">
            ${c.followers_count != null ? `<span>粉丝 ${c.followers_count}</span>` : ""}
            ${c.following_count != null ? `<span>关注 ${c.following_count}</span>` : ""}
            ${c.media_count != null ? `<span>媒体 ${c.media_count}</span>` : ""}
            ${c.location ? `<span>📍 ${esc(c.location)}</span>` : ""}
          </div>
          ${(handleChips || urlChips) ? `<div class="chip-row">${handleChips}${urlChips}</div>` : ""}
          <div class="note-row">
            <input type="text" id="note_${esc(p.key)}" value="${esc(p.note || "")}" placeholder="添加个人备注（如：大号/小号/画师）" />
            <button class="btn" style="flex:0 0 auto;" onclick="saveProfileNoteUI('${esc(p.key)}')">保存备注</button>
          </div>
          ${actionBtns}
          ${histHtml}
        </div>
      </article>
    `;
  }).join("");

  box.innerHTML = toolbar + cards;
}

function setProfileFilter(f) {
  profileFilter = f;
  renderProfilesView();
}

function jumpOrFillHandle(handle) {
  document.getElementById("searchInput").value = handle;
  document.getElementById("fetchInput").value = handle;
  renderProfilesView();
}

function openUserTimeline(user) {
  document.getElementById("userSel").value = user;
  document.querySelectorAll(".nav-tab").forEach(b => b.classList.remove("active"));
  document.querySelector('.nav-tab[data-view="tweets"]').classList.add("active");
  currentView = "tweets";
  loadUser(user);
}

async function quickFetchUser(username) {
  if (!username) return;
  document.getElementById("fetchInput").value = username;
  const res = await fetch("/api/fetch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target: username, full: false }),
  });
  const data = await res.json();
  showToast(data.message || data.error || "已提交抓取", !res.ok);
  await refreshSyncStatus();
}

async function syncLocalProfilesUI() {
  const res = await fetch("/api/profiles/sync-local", { method: "POST" });
  const data = await res.json();
  showToast(`已从本地扫描 ${data.scanned_json} 个文件，共维护 ${data.total_profiles} 个档案`);
  await loadProfiles();
}

async function fetchProfilesOnlineUI() {
  const target = document.getElementById("profFetchInp").value.trim();
  if (!target) return showToast("请输入要获取名片的用户名", true);
  const res = await fetch("/api/profiles/fetch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target }),
  });
  const data = await res.json();
  showToast(data.message || data.error || "已提交", !res.ok);
  await refreshSyncStatus();
}

async function importFollowingUI() {
  const account = document.getElementById("profFollowingInp").value.trim();
  if (!account) return showToast("请输入你的 X 用户名", true);
  const res = await fetch("/api/profiles/following", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ account }),
  });
  const data = await res.json();
  showToast(data.message || data.error || "已提交导入", !res.ok);
  await refreshSyncStatus();
}

async function saveProfileNoteUI(key) {
  const inp = document.getElementById(`note_${key}`);
  const note = inp ? inp.value : "";
  const res = await fetch("/api/profiles/note", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key, note, tags: [] }),
  });
  if (res.ok) {
    showToast("备注已保存");
    await loadProfiles();
  } else {
    showToast("保存备注失败", true);
  }
}

document.querySelectorAll(".nav-tab").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-tab").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    currentView = btn.dataset.view;
    visibleItemLimit = pageSize;
    if (globalSearchActive) runGlobalSearch(); else renderList();
  });
});

let archiveInfo = {};
let archivePoll;
let loadingBatch = false;

function cancelArchiveRequests() {
  clearTimeout(archivePoll);
  mediaVideoObserver?.disconnect();
  conversationLoads.clear();
  userLoadSequence++;
  loadingBatch = false;
  archiveInfo = {};
  activeDetailId = null;
  document.getElementById("archiveProgress").hidden = true;
}

function updateArchiveStatus(data) {
  archiveInfo = data;
  userTotalItems = data.total_items ?? allItems.length;
  diskMediaCount = data.disk_media_count || 0;
  diskJsonCount = data.disk_json_count || 0;
  const tweetCount = allItems.filter(x => !x.is_reply && !x.is_comment && !String(x.id).startsWith("media_")).length;
  const replyCount = allItems.filter(x => x.is_reply || x.is_comment).length;
  document.getElementById("stats").innerHTML =
    `本批推文: ${tweetCount}<br>本批回复: ${replyCount}<br>已载入记忆: ${allItems.length} / ${userTotalItems} 条<br>磁盘媒体文件: ${diskMediaCount}`;

  const progress = document.getElementById("archiveProgress");
  progress.hidden = !data.refreshing && !data.changed && !data.issues;
  const label = document.getElementById("archiveProgressLabel");
  const bar = document.getElementById("archiveProgressBar");
  bar.hidden = Boolean(data.changed || data.failed || !data.refreshing || !data.sources);
  bar.max = data.sources || 1;
  bar.value = data.processed || 0;
  document.getElementById("refreshArchive").hidden = !data.changed;
  label.textContent = data.changed ? "新分页已就绪" : data.failed ? "分页准备失败，稍后自动重试" :
    data.paused ? "同步完成后继续准备分页" : data.partial ? `后台准备中 · 已就绪 ${userTotalItems} 条` :
    data.refreshing ? "正在后台更新分页" : `无法读取的文件 · ${data.issues}`;
  const footer = document.getElementById("pageFooter");
  if (footer && !loadingBatch) footer.replaceWith(makePageFooter());
}

function makePageFooter() {
  const footer = document.createElement("div");
  footer.className = "load-more-wrap";
  footer.id = "pageFooter";
  const total = globalSearchActive ? globalSearchTotal : userTotalItems;
  const changing = !globalSearchActive && archiveInfo.changed;
  const pending = !globalSearchActive && archiveInfo.partial && allItems.length >= total;
  const label = document.createElement("span");
  label.textContent = changing ? "新分页已就绪" : `已加载 ${Math.min(visibleItemLimit, allItems.length)} / ${total} 条`;
  footer.append(label);
  if (changing || hasMoreItems() || visibleItemLimit < allItems.length) {
    const button = document.createElement("button");
    button.className = "btn primary";
    button.disabled = loadingBatch;
    button.textContent = changing ? "刷新列表" : pending ? "准备下一批" : "加载下一批";
    button.addEventListener("click", changing ? () => loadUser(currentUser) : requestMoreItems);
    footer.append(button);
  }
  return footer;
}

function observeArchiveProgress(sequence) {
  clearTimeout(archivePoll);
  if (!archiveInfo.refreshing || archiveInfo.changed || sequence !== userLoadSequence) return;
  archivePoll = setTimeout(async () => {
    if (sequence !== userLoadSequence || globalSearchActive) return;
    try {
      const params = new URLSearchParams({ user: currentUser, info: "1", generation: archiveInfo.generation });
      const res = await fetch(`/api/data?${params}`, { cache: "no-store" });
      const data = await res.json();
      if (sequence !== userLoadSequence || globalSearchActive) return;
      if (res.ok && !data.indexing && !loadingBatch) {
        const preview = archiveInfo.generation?.startsWith("preview-");
        if (data.changed && (!allItems.length || preview) && !activeDetailId) return loadUser(currentUser);
        if (!data.changed && !activeDetailId && allItems.length < pageSize && data.total_items > allItems.length) {
          await fetchUserBatch(allItems.length, sequence, pageSize - allItems.length);
          return;
        }
        updateArchiveStatus(data);
      }
    } catch { /* The service indicator tracks disconnects. */ }
    if (sequence === userLoadSequence) observeArchiveProgress(sequence);
  }, archiveInfo.failed ? 5000 : 1200);
}

async function loadUser(user) {
  if (!user) return;
  cancelArchiveRequests();
  clearTimeout(globalSearchTimer);
  globalSearchSequence++;
  globalSearchActive = false;
  document.getElementById("searchGlobal").checked = false;
  visibleItemLimit = pageSize;
  const sequence = userLoadSequence;
  currentUser = user;
  allItems = [];
  byId = {};
  threadReplies = {};
  userTotalItems = diskJsonCount = diskMediaCount = 0;
  document.getElementById("topTitle").textContent = `@${user}`;
  document.getElementById("stats").textContent = "加载中...";
  const box = document.getElementById("content");
  box.innerHTML = `<div class="row no-click loading-state"><span class="loading-spinner"></span><span>正在加载 @${esc(user)} 的归档…</span></div>`;
  await fetchUserBatch(0, sequence);
}

async function fetchArchivePage(user, offset, limit, sequence) {
  const params = new URLSearchParams({ user, offset, limit, compact: "1" });
  if (offset && archiveInfo.generation) params.set("generation", archiveInfo.generation);
  let delay = 200;
  while (sequence === userLoadSequence && !globalSearchActive) {
    const res = await fetch(`/api/data?${params}`, { cache: "no-store" });
    const data = await res.json();
    if (sequence !== userLoadSequence || globalSearchActive) return null;
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    if (res.status !== 202 && !data.indexing) return data;
    if (!offset) {
      const label = document.querySelector("#content .loading-state span:last-child");
      if (label) label.textContent = data.paused ? "同步完成后继续准备分页" : "正在准备首批贴文…";
    }
    await new Promise(resolve => setTimeout(resolve, delay));
    delay = Math.min(1500, delay * 1.5);
  }
  return null;
}

async function fetchUserBatch(offset, sequence, limit = pageSize) {
  if (loadingBatch || sequence !== userLoadSequence) return;
  loadingBatch = true;
  try {
    const data = await fetchArchivePage(currentUser, offset, limit, sequence);
    if (!data || sequence !== userLoadSequence || globalSearchActive) return;
    if (data.changed) {
      updateArchiveStatus(data);
      return;
    }
    allItems.push(...data.items);
    Object.assign(threadReplies, data.thread_replies);
    for (const item of data.items) {
      byId[item.id] = item;
      if (item.tweet_id) byId[item.tweet_id] = item;
    }
    visibleItemLimit = Math.max(pageSize, allItems.length);
    updateArchiveStatus(data);
    if (!activeDetailId) renderList();
  } catch (error) {
    if (sequence !== userLoadSequence) return;
    if (offset) showToast(`加载下一批失败：${error.message}`, true);
    else {
      document.getElementById("content").innerHTML = `<div class="row no-click">${esc(error.message)} <button class="btn" id="retryArchive">重试</button></div>`;
      document.getElementById("retryArchive").onclick = () => loadUser(currentUser);
    }
  } finally {
    if (sequence === userLoadSequence) {
      loadingBatch = false;
      document.getElementById("pageFooter")?.replaceWith(makePageFooter());
      observeArchiveProgress(sequence);
    }
  }
}

let userDirectoryDetails = [];
document.addEventListener("archive-ready", () => {
  if (!loadingBatch) refreshUsers(true, true);
});

function renderUserOptions() {
  const sel = document.getElementById("userSel");
  const order = document.getElementById("userOrder").value;
  const users = [...userDirectoryDetails];
  if (order === "name") users.sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base" }));
  if (order === "id") users.sort((a, b) => {
    const validA = /^\d+$/.test(a.user_id), validB = /^\d+$/.test(b.user_id);
    if (!validA || !validB) return Number(!validA) - Number(!validB);
    const x = BigInt(a.user_id), y = BigInt(b.user_id);
    return x < y ? -1 : x > y ? 1 : 0;
  });
  sel.innerHTML = users.map(u => `<option value="${esc(u.name)}">${esc(u.nick || u.name)} · @${esc(u.name)}${u.user_id ? ` · ID ${esc(u.user_id)}` : ""}</option>`).join("");
  if (users.some(u => u.name === currentUser)) sel.value = currentUser;
  return users;
}

document.getElementById("userOrder").addEventListener("change", () => {
  localStorage.setItem("archive-user-order", document.getElementById("userOrder").value);
  renderUserOptions();
});
document.getElementById("userOrder").value = ["fetch", "id", "name"].includes(localStorage.getItem("archive-user-order")) ? localStorage.getItem("archive-user-order") : "fetch";

async function refreshUsers(keepCurrent = true, preserveView = false) {
  const res = await fetch("/api/users?details=1");
  const users = await res.json();
  userDirectoryDetails = users;
  document.getElementById("userCountBadge").textContent = `${users.length} 账号`;
  const sel = document.getElementById("userSel");
  const ordered = renderUserOptions();
  if (users.length) {
    const target = (keepCurrent && currentUser && users.some(u => u.name === currentUser)) ? currentUser : ordered[0].name;
    sel.value = target;
    if (preserveView && target === currentUser && !globalSearchActive && archiveInfo.generation) {
      archiveInfo.refreshing = true;
      observeArchiveProgress(userLoadSequence);
    } else if (!preserveView || !globalSearchActive) {
      await loadUser(target);
    }
  }
  if (document.getElementById("targetChecklist").closest("details").open) refreshTargetChecklist();
}

document.getElementById("targetChecklist").closest("details").addEventListener("toggle", event => {
  if (event.currentTarget.open) refreshTargetChecklist();
});

async function refreshTargetChecklist() {
  try {
    const res = await fetch("/api/targets");
    const rows = await res.json();
    const box = document.getElementById("targetChecklist");
    if (!box) return;
    const tracked = rows.filter(r => r.in_targets);
    if (!tracked.length) {
      box.innerHTML = `<div style="color:var(--muted);font-size:11px;">暂无已登记主账号</div>`;
      return;
    }
    box.innerHTML = tracked.map(r => `
      <label class="check-row" style="margin-bottom:4px;">
        <input type="checkbox" class="sync-target-chk" value="${esc(r.username)}" checked />
        <span>@${esc(r.username)} <span style="color:var(--muted);">(${r.present_files} 文件)</span></span>
      </label>
    `).join("");
  } catch (e) {}
}

async function refreshSyncStatus() {
  try {
    const res = await fetch("/api/sync-status");
    const st = await res.json();
    const badge = document.getElementById("syncBadge");
    const text = document.getElementById("syncStatusText");
    const logs = document.getElementById("syncLogs");
    const btnFetch = document.getElementById("btnFetch");
    const btnSync = document.getElementById("btnSyncAll");
    const btnResume = document.getElementById("btnResume");
    const pending = st.pending_resume || [];

    btnResume.textContent = pending.length ? `继续上次 (${pending.length})` : "继续上次";

    if (st.running) {
      badge.textContent = "运行中";
      badge.style.background = "#ff7a0033";
      badge.style.color = "#ff7a00";
      const ss = st.sync_state || {};
      const prog = ss.running ? ` (${ss.completed || 0}/${ss.total || 0} ${ss.current_target || ""})` : "";
      text.textContent = `${st.task_name}${prog}...`;
      btnFetch.disabled = true;
      btnSync.disabled = true;
      btnResume.disabled = true;
      wasRunning = true;
      if (!pollTimer) {
        pollTimer = setInterval(refreshSyncStatus, 2500);
      }
    } else {
      badge.textContent = st.last_error ? "出错" : "空闲";
      badge.style.background = st.last_error ? "#f4212e33" : "#1d9bf022";
      badge.style.color = st.last_error ? "#f4212e" : "#1d9bf0";
      btnFetch.disabled = false;
      btnSync.disabled = false;
      btnResume.disabled = pending.length === 0;
      if (st.last_error) {
        text.textContent = `失败: ${st.last_error}`;
      } else if (st.sync_state && st.sync_state.finished_at) {
        const ss = st.sync_state;
        text.textContent = `${ss.mode || "同步"}: 成功 ${ss.ok_count || 0} / 失败 ${ss.fail_count || 0} / 待继续 ${pending.length}`;
      } else {
        text.textContent = "就绪";
      }
      if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
      if (wasRunning) {
        wasRunning = false;
        showToast("同步与整理已完成");
        await refreshUsers(true, true);
        await loadProfiles();
      }
    }
    if (st.recent_logs && st.recent_logs.length) {
      logs.textContent = st.recent_logs.join("\n");
      logs.scrollTop = logs.scrollHeight;
    }
  } catch (e) {}
}

function _fmtCountdown(isoStr) {
  if (!isoStr) return "已到期";
  const diffMs = new Date(isoStr).getTime() - Date.now();
  if (diffMs <= 0) return "已到期";
  const sec = Math.floor(diffMs / 1000);
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function updateScheduleCountdowns() {
  if (!lastScheduleData) return;
  const cdEl = document.getElementById("schedCountdown");
  if (cdEl) {
    if (lastScheduleData.due_count > 0) {
      cdEl.textContent = `倒计时: 已有 ${lastScheduleData.due_count} 个账号到期`;
    } else if (lastScheduleData.nearest_next_run) {
      cdEl.textContent = `最近下次同步: ${_fmtCountdown(lastScheduleData.nearest_next_run)}`;
    } else {
      cdEl.textContent = "倒计时: 等待首次同步";
    }
  }
  document.querySelectorAll(".sched-user-cd").forEach(el => {
    el.textContent = _fmtCountdown(el.dataset.next);
  });
}

function syncSchedModeInputs() {
  const mode = document.getElementById("schedMode").value;
  document.getElementById("schedCustomBox").style.display = mode === "custom" ? "block" : "none";
  document.getElementById("schedDailyBox").style.display = mode === "daily" ? "block" : "none";
}

async function refreshScheduleStatus() {
  try {
    const res = await fetch("/api/schedule");
    const st = await res.json();
    lastScheduleData = st;

    const badge = document.getElementById("schedBadge");
    const desc = document.getElementById("schedDesc");
    if (st.loaded) {
      badge.textContent = "已启用";
      badge.style.background = "#00ba7c33";
      badge.style.color = "#00ba7c";
    } else if (st.installed) {
      badge.textContent = "未加载";
      badge.style.background = "#ff7a0033";
      badge.style.color = "#ff7a00";
    } else {
      badge.textContent = "未启用";
      badge.style.background = "#71767b33";
      badge.style.color = "#71767b";
    }
    desc.textContent = st.schedule_desc || "未配置";

    const cfg = st.config || {};
    document.getElementById("schedMode").value = cfg.mode || "smart";
    document.getElementById("schedCustomHours").value = cfg.custom_interval_hours || 6;
    document.getElementById("schedDailyTime").value = cfg.daily_time || "03:00";
    syncSchedModeInputs();

    const listBox = document.getElementById("schedUserList");
    const perUser = st.per_user || [];
    listBox.innerHTML = perUser.map(u => `
      <div class="schedule-user-row">
        <label class="check-row" style="margin-bottom:3px;">
          <input type="checkbox" class="sched-user-chk" value="${esc(u.username)}" ${u.enabled ? "checked" : ""} />
          <span>@${esc(u.username)}</span>
        </label>
        <input class="sched-interval" type="number" min="0.0167" step="any" data-user="${esc(u.username)}" value="${esc(st.config?.user_overrides?.[u.username] || st.config?.user_overrides?.[u.username.toLowerCase()] || "")}" placeholder="${esc(String(u.interval_hours))} h" aria-label="${esc(u.username)} interval in hours" />
        <span class="sched-user-cd" data-next="${esc(u.next_run_at || "")}" style="color:var(--accent);"></span>
      </div>
    `).join("");

    updateScheduleCountdowns();
    if (!countdownTimer) {
      countdownTimer = setInterval(updateScheduleCountdowns, 1000);
    }
  } catch (e) {}
}

document.getElementById("applyBatchInterval").addEventListener("click", () => {
  const value = Number(document.getElementById("batchInterval").value);
  if (!Number.isFinite(value) || value < 0.0167) return showToast("请输入有效的间隔小时数", true);
  document.querySelectorAll(".sched-user-chk:checked").forEach(chk => {
    const field = Array.from(document.querySelectorAll(".sched-interval")).find(el => el.dataset.user === chk.value);
    if (field) field.value = value;
  });
});

document.getElementById("resetBatchInterval").addEventListener("click", () => {
  const selected = new Set(Array.from(document.querySelectorAll(".sched-user-chk:checked")).map(el => el.value));
  document.querySelectorAll(".sched-interval").forEach(el => { if (selected.has(el.dataset.user)) el.value = ""; });
});

document.getElementById("saveIntervals").addEventListener("click", async () => {
  const overrides = {};
  for (const field of document.querySelectorAll(".sched-interval")) {
    if (!field.value) continue;
    const hours = Number(field.value);
    if (!Number.isFinite(hours) || hours < 0.0167) return showToast("请输入有效的间隔小时数", true);
    overrides[field.dataset.user] = hours;
  }
  const res = await fetch("/api/schedule", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "save_config", user_overrides: overrides }) });
  const data = await res.json();
  if (!res.ok) return showToast(data.error || "保存失败", true);
  showToast("账号间隔已保存");
  await refreshScheduleStatus();
});

async function refreshTokenStatus() {
  try {
    const res = await fetch("/api/tokens");
    const st = await res.json();
    const badge = document.getElementById("tokenBadge");
    const info = document.getElementById("tokenInfo");
    if (st.configured) {
      badge.textContent = "已配置";
      badge.style.background = "#00ba7c33";
      badge.style.color = "#00ba7c";
      info.textContent = `来源: ${st.source} · auth: ${st.auth_token_masked}`;
    } else {
      badge.textContent = "未配置";
      badge.style.background = "#f4212e33";
      badge.style.color = "#f4212e";
      info.textContent = "请填写 auth_token 与 ct0";
    }
  } catch (e) {}
}

document.getElementById("refreshArchive").addEventListener("click", () => loadUser(currentUser));
document.getElementById("userSel").addEventListener("change", e => loadUser(e.target.value));

document.getElementById("toggleLogs").addEventListener("click", () => {
  const el = document.getElementById("syncLogs");
  el.style.display = el.style.display === "block" ? "none" : "block";
});

document.getElementById("toggleTokenEdit").addEventListener("click", () => {
  const el = document.getElementById("tokenForm");
  el.style.display = el.style.display === "block" ? "none" : "block";
});

document.getElementById("btnSaveToken").addEventListener("click", async () => {
  const auth_token = document.getElementById("inpAuthToken").value.trim();
  const ct0 = document.getElementById("inpCt0").value.trim();
  if (!auth_token || !ct0) return showToast("请同时填写 auth_token 和 ct0", true);
  const res = await fetch("/api/tokens", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ auth_token, ct0 }),
  });
  const data = await res.json();
  if (!res.ok) return showToast(data.error || "保存失败", true);
  document.getElementById("inpAuthToken").value = "";
  document.getElementById("inpCt0").value = "";
  document.getElementById("tokenForm").style.display = "none";
  showToast("Token 已保存到 tokens.json");
  await refreshTokenStatus();
});

async function confirmWithEstimate(rawTarget, full) {
  try {
    const res = await fetch("/api/estimate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target: rawTarget || "", full }),
    });
    const est = await res.json();
    const msg =
      `【${est.mode} 预估数据量】\n` +
      `• 涉及账号: ${est.total_accounts} 个（已有归档 ${est.existing_accounts} / 新账号 ${est.new_accounts}）\n` +
      `• 本地已有: ${est.local_files} 个文件（${est.local_mb} MB）\n` +
      `• 预计扫描推文: 约 ${est.est_tweets_to_scan} 条\n` +
      `• 预计新增媒体: 约 ${est.est_media_to_fetch} 个（约 ${est.est_download_mb} MB）\n\n` +
      `确认开始执行吗？`;
    return window.confirm(msg);
  } catch (e) {
    return true;
  }
}

document.getElementById("btnFetch").addEventListener("click", async () => {
  const target = document.getElementById("fetchInput").value.trim();
  if (!target) return showToast("请输入至少一个用户名或链接", true);
  const full = document.getElementById("chkFullScan").checked;
  if (!(await confirmWithEstimate(target, full))) return;
  const res = await fetch("/api/fetch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target, full }),
  });
  const data = await res.json();
  showToast(data.message || data.error || "已提交", !res.ok);
  await refreshSyncStatus();
});

document.getElementById("btnResume").addEventListener("click", async () => {
  const full = document.getElementById("chkFullScan").checked;
  const res = await fetch("/api/resume", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ full }),
  });
  const data = await res.json();
  showToast(data.message || data.error || "已提交续传", !res.ok);
  await refreshSyncStatus();
});

document.getElementById("btnSyncAll").addEventListener("click", async () => {
  const full = document.getElementById("chkFullScan").checked;
  if (!(await confirmWithEstimate("", full))) return;
  const res = await fetch("/api/sync-all", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ full }),
  });
  const data = await res.json();
  showToast(data.message || data.error || "已开始全量同步", !res.ok);
  await refreshSyncStatus();
});

document.getElementById("btnToggleTargets").addEventListener("click", () => {
  const chks = Array.from(document.querySelectorAll(".sync-target-chk"));
  const allChecked = chks.every(c => c.checked);
  chks.forEach(c => { c.checked = !allChecked; });
});

document.getElementById("btnSyncSelected").addEventListener("click", async () => {
  const selected = Array.from(document.querySelectorAll(".sync-target-chk"))
    .filter(c => c.checked)
    .map(c => c.value);
  if (!selected.length) return showToast("请至少勾选一个要同步的账号", true);
  const targetStr = selected.join("\n");
  const full = document.getElementById("chkFullScan").checked;
  if (!(await confirmWithEstimate(targetStr, full))) return;
  const res = await fetch("/api/fetch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target: targetStr, full }),
  });
  const data = await res.json();
  showToast(data.message || data.error || "已提交选中同步", !res.ok);
  await refreshSyncStatus();
});

document.getElementById("btnOrganize").addEventListener("click", async () => {
  const res = await fetch("/api/organize", { method: "POST" });
  const data = await res.json();
  const msg = `整理完成: 移动 ${data.moved_files || 0} 个文件，刷新 ${data.manifests_refreshed || 0} 个清单`;
  document.getElementById("syncStatusText").textContent = msg;
  showToast(msg);
  await refreshUsers(true);
});

document.getElementById("schedMode").addEventListener("change", syncSchedModeInputs);

function _collectSchedulePayload(action) {
  const mode = document.getElementById("schedMode").value;
  const interval_hours = Number(document.getElementById("schedCustomHours").value) || 6;
  const daily_time = document.getElementById("schedDailyTime").value.trim() || "03:00";
  const enabled_targets = Array.from(document.querySelectorAll(".sched-user-chk"))
    .filter(c => c.checked)
    .map(c => c.value);
  return { action, mode, interval_hours, daily_time, enabled_targets };
}

document.getElementById("btnSchedEnable").addEventListener("click", async () => {
  const payload = _collectSchedulePayload("install");
  const res = await fetch("/api/schedule", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) showToast(data.error || "启用失败", true);
  else showToast("智能定时任务已启用");
  await refreshScheduleStatus();
});

document.getElementById("btnSchedDisable").addEventListener("click", async () => {
  const res = await fetch("/api/schedule", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "uninstall" }),
  });
  const data = await res.json();
  if (!res.ok) showToast(data.error || "停用失败", true);
  else showToast("定时任务已停用");
  await refreshScheduleStatus();
});

document.getElementById("btnSchedRunDue").addEventListener("click", async () => {
  await fetch("/api/schedule", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(_collectSchedulePayload("save_config")),
  });
  const res = await fetch("/api/schedule", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "run_due", force_all: false }),
  });
  const data = await res.json();
  showToast(data.message || data.error || "已触发到期任务", !res.ok);
  await refreshSyncStatus();
});

async function init() {
  const params = new URLSearchParams(window.location.search);
  const urlUser = params.get("user");
  if (urlUser) currentUser = urlUser;
  const firstPage = refreshUsers(Boolean(urlUser));
  refreshSyncStatus();
  refreshTokenStatus();
  await firstPage;
  refreshScheduleStatus();
}

init();
