/* Viral Clip Studio v2 — Live Composite Preview + Interactive Multi-Track Timeline */
const state = {
  videos: [],
  sfx: [],
  sfxCategories: [],
  activeSfxCat: "All",
  sfxSearch: "",
  voiceovers: [],
  exports: [],
  activeVideoId: null,
  playerMode: "source",     // "source" | "preview"
  timelineClips: [],        // { id, video_id, label, start, end, speed, orig_volume, flip_h }
  sfxEvents: [],            // { id, sfx_id, name, at_sec, volume }
  voEvents: [],             // { id, voiceover_id, name, duration, at_sec, volume }
  textOverlays: [],         // { id, text, start_sec, end_sec, position, color, bg_style, font_size }
  masterVol: 0.2,
  lastNonZeroVol: 0.2,
  autoDuck: true,
  duckLevel: 0.2,
  playhead: 0,
  tlZoom: 1,
  selected: null,           // { type: 'clip'|'sfx'|'vo'|'text', id }
  momentsCache: {},         // video_id -> moments[]
  waveCache: {},            // video_id -> bars[]

  // Source preview
  previewStopAt: null,
  sfxAudioPreview: null,

  // Live composite timeline playback engine
  tlPlaying: false,
  tlRaf: null,
  tlLastTick: 0,
  tlActiveClipIdx: -1,
  tlFiredSfx: new Set(),
  tlActiveAudios: new Map(), // key -> { audio, gain, srcNode }
  audioCtx: null,

  // Recording
  recorder: null,
  recChunks: [],
  recMode: null,
  recInterval: null,
  recSeconds: 0,
  recStartAt: 0,
};

const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const uid = () => Math.random().toString(36).slice(2, 9);
const LABEL_COL_PX = 54;

function fmtSec(sec, showMs = true) {
  const s = Math.max(0, Number(sec) || 0);
  const m = Math.floor(s / 60);
  const r = s - m * 60;
  if (m > 0) return `${String(m).padStart(2, "0")}:${r.toFixed(showMs ? 1 : 0).padStart(showMs ? 4 : 2, "0")}`;
  return `${r.toFixed(showMs ? 1 : 0)}s`;
}

function fmtClock(sec) {
  const s = Math.max(0, Number(sec) || 0);
  const m = Math.floor(s / 60);
  const r = s - m * 60;
  return `${String(m).padStart(2, "0")}:${r.toFixed(1).padStart(4, "0")}`;
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), 2400);
}

function setStatus(sel, msg, kind = "") {
  const el = $(sel);
  if (!el) return;
  el.textContent = msg;
  el.className = "status-line" + (sel.includes("sfx") || sel.includes("vo") ? " compact" : "") + (kind ? ` ${kind}` : "");
}

function clipOutDur(c) {
  return Math.max(0.2, (Number(c.end) - Number(c.start)) / (Number(c.speed) || 1));
}

function getClipSpans() {
  let cursor = 0;
  return state.timelineClips.map((c, idx) => {
    const dur = clipOutDur(c);
    const span = { idx, clip: c, tStart: cursor, tEnd: cursor + dur, dur };
    cursor += dur;
    return span;
  });
}

function totalTimelineDuration() {
  return state.timelineClips.reduce((sum, c) => sum + clipOutDur(c), 0);
}

function timelineScaleDuration() {
  const d = totalTimelineDuration();
  const maxEvent = Math.max(
    0,
    ...state.sfxEvents.map((e) => Number(e.at_sec) + 1.5),
    ...state.voEvents.map((e) => Number(e.at_sec) + (Number(e.duration) || 2)),
    ...state.textOverlays.map((t) => Number(t.end_sec)),
  );
  return Math.max(10, d, maxEvent);
}

function saveDraft() {
  try {
    localStorage.setItem("vcs_draft_v1", JSON.stringify({
      timelineClips: state.timelineClips,
      sfxEvents: state.sfxEvents,
      voEvents: state.voEvents,
      textOverlays: state.textOverlays,
      masterVol: state.masterVol,
      autoDuck: state.autoDuck,
      activeVideoId: state.activeVideoId,
    }));
  } catch (_) {}
}

function loadDraft() {
  try {
    const raw = localStorage.getItem("vcs_draft_v1");
    if (!raw) return;
    const d = JSON.parse(raw);
    if (Array.isArray(d.timelineClips)) state.timelineClips = d.timelineClips;
    if (Array.isArray(d.sfxEvents)) state.sfxEvents = d.sfxEvents;
    if (Array.isArray(d.voEvents)) state.voEvents = d.voEvents;
    if (Array.isArray(d.textOverlays)) state.textOverlays = d.textOverlays;
    if (typeof d.masterVol === "number") {
      state.masterVol = d.masterVol;
      if (d.masterVol > 0) state.lastNonZeroVol = d.masterVol;
    }
    if (typeof d.autoDuck === "boolean") state.autoDuck = d.autoDuck;
    if (d.activeVideoId) state.activeVideoId = d.activeVideoId;
  } catch (_) {}
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let errText = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      errText = data.detail || errText;
    } catch (_) {}
    throw new Error(errText);
  }
  return res.json();
}

// --- Tabs ---
function switchTab(name) {
  if (name !== "studio") stopTimelinePlayback();
  $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
  if (name === "exports") renderExportSummary();
  if (name === "studio") renderTimeline();
}

function switchSubtab(name) {
  $$(".subtab-btn").forEach((b) => b.classList.toggle("active", b.dataset.subtab === name));
  $$(".subtab-panel").forEach((p) => p.classList.toggle("active", p.id === `subtab-${name}`));
}

// --- Player Mode Switch ---
function setPlayerMode(mode) {
  state.playerMode = mode;
  const isPreview = mode === "preview";
  $("#modeSourceBtn").classList.toggle("active", !isPreview);
  $("#modePreviewBtn").classList.toggle("active", isPreview);
  $("#sourcePlayer").style.display = isPreview ? "none" : "block";
  $("#previewPlayer").style.display = isPreview ? "block" : "none";
  $("#sourceControls").classList.toggle("hidden", isPreview);

  if (!isPreview) {
    stopTimelinePlayback();
    $("#liveOverlayLayer").innerHTML = "";
    $("#playerBadge").classList.add("hidden");
    const hasSrc = Boolean(state.videos.find((v) => v.id === state.activeVideoId));
    $("#playerEmpty").classList.toggle("hidden", hasSrc);
    $("#playerEmptyText").textContent = "No video loaded yet";
  } else {
    $("#sourcePlayer").pause();
    const hasClips = state.timelineClips.length > 0;
    $("#playerEmpty").classList.toggle("hidden", hasClips);
    $("#playerEmptyText").textContent = "Timeline khali hai — Source Clip ya Moments se + Add Clip dabao!";
    if (hasClips) syncPreviewFrame(state.playhead, false);
  }
}

// --- Load All Data ---
async function loadAll() {
  const [health, videos, sfx, sfxCategories, voiceovers, exports] = await Promise.all([
    api("/api/health").catch(() => ({ available_browsers: [], has_cookies_file: false })),
    api("/api/videos"),
    api("/api/sfx"),
    api("/api/sfx/categories"),
    api("/api/voiceovers"),
    api("/api/exports"),
  ]);
  updateCookiesDropdown(health.available_browsers || [], Boolean(health.has_cookies_file));
  state.videos = videos;
  state.sfx = sfx;
  state.sfxCategories = sfxCategories;
  state.voiceovers = voiceovers;
  state.exports = exports;

  const vidIds = new Set(videos.map((v) => v.id));
  const sfxIds = new Set(sfx.map((s) => s.id));
  const voIds = new Set(voiceovers.map((v) => v.id));
  state.timelineClips = state.timelineClips.filter((c) => vidIds.has(c.video_id));
  state.sfxEvents = state.sfxEvents.filter((e) => sfxIds.has(e.sfx_id));
  state.voEvents = state.voEvents.filter((e) => voIds.has(e.voiceover_id));

  if (!state.activeVideoId || !vidIds.has(state.activeVideoId)) {
    state.activeVideoId = videos[0]?.id || null;
  }

  renderVideos();
  renderActiveVideo();
  renderAudioBar();
  renderSfxBoard();
  renderVoiceoverLibrary();
  renderTextQuickList();
  renderTimeline();
  renderSelectedInspector();
  renderExports();
  updateStats();
}

// --- Videos & Waveform ---
function renderVideos() {
  const lib = $("#videoLibrary");
  const switcher = $("#videoSwitcher");

  switcher.innerHTML = state.videos.length
    ? state.videos.map((v) => {
        const cnt = state.timelineClips.filter((c) => c.video_id === v.id).length;
        return `<option value="${v.id}" ${v.id === state.activeVideoId ? "selected" : ""}>${escapeHtml(v.title.slice(0, 34))}${cnt ? ` (${cnt} added)` : ""}</option>`;
      }).join("")
    : `<option value="">No videos</option>`;

  if (!state.videos.length) {
    lib.innerHTML = `<p class="muted">Abhi koi video nahi hai. Link paste karke Download karo ya local MP4 upload karo.</p>`;
    return;
  }

  lib.innerHTML = state.videos.map((v) => {
    const cnt = state.timelineClips.filter((c) => c.video_id === v.id).length;
    return `
      <div class="video-card">
        ${v.thumbnail ? `<img class="video-thumb" src="/media/videos/${encodeURIComponent(v.thumbnail)}" alt="" />` : `<div class="video-thumb"></div>`}
        <div class="video-body">
          <div class="video-title" title="${escapeHtml(v.title)}">${escapeHtml(v.title)}</div>
          <div class="video-meta">
            <span class="badge">${escapeHtml(v.platform || "Video")}</span>
            ${cnt ? `<span class="badge emerald">✓ ${cnt} clip${cnt > 1 ? "s" : ""} added</span>` : ""}
            <span>${fmtSec(v.duration)}</span>
            <span>${v.size_mb} MB</span>
          </div>
          <div class="video-actions">
            <button class="btn primary small" onclick="openVideoInStudio('${v.id}')">Open Studio</button>
            <button class="btn ghost small" onclick="quickAddFullVideo('${v.id}')">+ Full</button>
            <button class="btn danger ghost small" onclick="deleteVideo('${v.id}')">✕</button>
          </div>
        </div>
      </div>
    `;
  }).join("");
}

async function loadWaveform(videoId) {
  if (state.waveCache[videoId]) {
    renderWaveformBars(state.waveCache[videoId]);
    return;
  }
  $("#waveHint").textContent = "Loading waveform...";
  try {
    const data = await api(`/api/videos/${videoId}/waveform?bins=140`);
    state.waveCache[videoId] = data.bars || [];
    if (state.activeVideoId === videoId) renderWaveformBars(state.waveCache[videoId]);
  } catch (_) {
    $("#waveHint").textContent = "Click to jump";
  }
}

function renderWaveformBars(bars) {
  $("#waveformBars").innerHTML = bars
    .map((h) => `<div class="wf-bar" style="height:${Math.round(Math.max(8, h * 92))}%;"></div>`)
    .join("");
  $("#waveHint").textContent = "Click waveform to jump";
  updateWaveformOverlay();
}

function updateWaveformOverlay() {
  const v = state.videos.find((x) => x.id === state.activeVideoId);
  const dur = Math.max(0.1, Number(v?.duration) || 1);
  const inS = Math.max(0, Number($("#inPoint").value) || 0);
  const outS = Math.min(dur, Math.max(inS, Number($("#outPoint").value) || dur));
  const sel = $("#waveformSelection");
  sel.style.left = `${(inS / dur) * 100}%`;
  sel.style.width = `${Math.max(0.5, ((outS - inS) / dur) * 100)}%`;
  const cur = $("#sourcePlayer").currentTime || 0;
  $("#waveformHead").style.left = `${Math.min(100, (cur / dur) * 100)}%`;

  const spd = Number($("#clipSpeed").value) || 1;
  $("#cutDurPill").textContent = `Cut: ${((outS - inS) / spd).toFixed(1)}s`;
}

function renderActiveVideo() {
  const v = state.videos.find((x) => x.id === state.activeVideoId);
  const player = $("#sourcePlayer");
  if (!v) {
    player.removeAttribute("src");
    player.load();
    if (state.playerMode === "source") $("#playerEmpty").classList.remove("hidden");
    return;
  }
  if (state.playerMode === "source") $("#playerEmpty").classList.add("hidden");
  const targetSrc = `/media/videos/${encodeURIComponent(v.filename)}`;
  if (!player.src.endsWith(targetSrc)) {
    player.src = targetSrc;
    $("#inPoint").value = 0;
    $("#outPoint").value = Math.min(Number(v.duration) || 15, 18).toFixed(1);
    loadWaveform(v.id);
    if (state.momentsCache[v.id]) renderMoments(state.momentsCache[v.id]);
    else $("#momentsList").innerHTML = `<p class="muted small-msg">Click <strong>✨ Find</strong> to scan loud laughs &amp; viral peaks.</p>`;
  }
  applySourcePreviewFx();
  updateWaveformOverlay();
}

function applySourcePreviewFx() {
  const p = $("#sourcePlayer");
  p.volume = Math.max(0, Math.min(1, state.masterVol));
  p.muted = state.masterVol <= 0.001;
  p.style.transform = $("#clipFlip").checked ? "scaleX(-1)" : "";
  p.playbackRate = Number($("#clipSpeed").value) || 1;
}

window.openVideoInStudio = function (id) {
  state.activeVideoId = id;
  renderActiveVideo();
  renderVideos();
  setPlayerMode("source");
  switchTab("studio");
  saveDraft();
};

window.quickAddFullVideo = function (id) {
  const v = state.videos.find((x) => x.id === id);
  if (!v) return;
  const clip = {
    id: uid(),
    video_id: v.id,
    label: v.title.slice(0, 28),
    start: 0,
    end: Number(v.duration) || 10,
    speed: 1,
    orig_volume: 1,
    flip_h: false,
  };
  state.timelineClips.push(clip);
  state.selected = { type: "clip", id: clip.id };
  renderAllStudio();
  saveDraft();
  toast(`Added "${v.title.slice(0, 22)}" to timeline`);
};

window.deleteVideo = async function (id) {
  if (!confirm("Delete this source video from library?")) return;
  await api(`/api/videos/${id}`, { method: "DELETE" });
  state.videos = state.videos.filter((v) => v.id !== id);
  state.timelineClips = state.timelineClips.filter((c) => c.video_id !== id);
  if (state.activeVideoId === id) state.activeVideoId = state.videos[0]?.id || null;
  renderVideos();
  renderActiveVideo();
  renderAllStudio();
  saveDraft();
};

function updateCookiesDropdown(availableBrowsers, hasCookiesFile) {
  const sel = $("#cookiesBrowser");
  if (!sel) return;
  const avail = new Set(availableBrowsers || []);
  const labels = { chrome: "Chrome", safari: "Safari", brave: "Brave", firefox: "Firefox", edge: "Edge" };
  let opts = `<option value="">Cookies: None (recommended)</option>`;
  if (hasCookiesFile) opts += `<option value="file">Cookies: Uploaded cookies.txt ✓</option>`;
  for (const [k, label] of Object.entries(labels)) {
    if (avail.has(k)) {
      opts += `<option value="${k}">Cookies: ${label} (local)</option>`;
    }
  }
  const prev = sel.value;
  sel.innerHTML = opts;
  if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
  else if (hasCookiesFile) sel.value = "file";
  else sel.value = "";

  const tip = $("#cookiesTipBox");
  if (tip && avail.size === 0) {
    tip.innerHTML = `<strong>Online server (Render):</strong> Is server pe Chrome cookies nahi hote, isliye <em>Cookies: None</em> automatic default hai. Agar koi video login/bot-check maange to <em>+ cookies.txt</em> upload karo ya right side se MP4 upload kar do.`;
  }
}

$("#uploadCookiesInput")?.addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  try {
    await api("/api/cookies/upload", { method: "POST", body: fd });
    const health = await api("/api/health");
    updateCookiesDropdown(health.available_browsers || [], true);
    $("#cookiesBrowser").value = "file";
    setStatus("#downloadStatus", "cookies.txt uploaded! Ab Download Video click karo.", "ok");
    toast("cookies.txt saved");
    e.target.value = "";
  } catch (err) {
    setStatus("#downloadStatus", err.message, "error");
  }
});

// --- Download & Upload ---
$("#downloadBtn").addEventListener("click", async () => {
  const url = $("#downloadUrl").value.trim();
  if (!url) return setStatus("#downloadStatus", "Paste a valid video URL first.", "error");
  const btn = $("#downloadBtn");
  btn.disabled = true;
  setStatus("#downloadStatus", "Downloading video with yt-dlp...");
  try {
    const entry = await api("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, cookies_browser: $("#cookiesBrowser").value }),
    });
    state.videos.unshift(entry);
    state.activeVideoId = entry.id;
    $("#downloadUrl").value = "";
    renderVideos();
    renderActiveVideo();
    setStatus("#downloadStatus", `Downloaded: ${entry.title} (${fmtSec(entry.duration)})`, "ok");
    setPlayerMode("source");
    switchTab("studio");
    saveDraft();
    toast("Video loaded in Studio!");
  } catch (e) {
    setStatus("#downloadStatus", e.message, "error");
  } finally {
    btn.disabled = false;
  }
});

$("#uploadVideoInput").addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  setStatus("#uploadStatus", `Uploading ${file.name}...`);
  const fd = new FormData();
  fd.append("file", file);
  fd.append("title", $("#uploadVideoTitle").value.trim());
  try {
    const entry = await api("/api/upload-video", { method: "POST", body: fd });
    state.videos.unshift(entry);
    state.activeVideoId = entry.id;
    $("#uploadVideoTitle").value = "";
    e.target.value = "";
    renderVideos();
    renderActiveVideo();
    setPlayerMode("source");
    switchTab("studio");
    saveDraft();
    toast("Local video uploaded!");
  } catch (err) {
    setStatus("#uploadStatus", err.message, "error");
  }
});

$("#refreshVideosBtn").addEventListener("click", loadAll);
$("#videoSwitcher").addEventListener("change", (e) => {
  state.activeVideoId = e.target.value || null;
  renderActiveVideo();
  saveDraft();
});
$("#quickAddFullBtn").addEventListener("click", () => {
  if (state.activeVideoId) window.quickAddFullVideo(state.activeVideoId);
});

// --- Source Trimmer Events ---
$("#waveformWrap").addEventListener("click", (e) => {
  const v = state.videos.find((x) => x.id === state.activeVideoId);
  if (!v) return;
  const rect = e.currentTarget.getBoundingClientRect();
  const frac = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
  $("#sourcePlayer").currentTime = frac * (Number(v.duration) || 1);
  updateWaveformOverlay();
});

$("#srcPlayBtn").addEventListener("click", () => {
  const p = $("#sourcePlayer");
  if (p.paused) p.play();
  else p.pause();
});
$("#sourcePlayer").addEventListener("play", () => { $("#srcPlayBtn").textContent = "⏸"; });
$("#sourcePlayer").addEventListener("pause", () => { $("#srcPlayBtn").textContent = "▶"; });
$("#sourcePlayer").addEventListener("timeupdate", () => {
  const p = $("#sourcePlayer");
  if (state.previewStopAt !== null && p.currentTime >= state.previewStopAt) {
    p.pause();
    state.previewStopAt = null;
  }
  updateWaveformOverlay();
});

["#inPoint", "#outPoint", "#clipSpeed", "#clipFlip"].forEach((sel) => {
  $(sel).addEventListener("input", () => {
    updateWaveformOverlay();
    applySourcePreviewFx();
  });
});

$("#setInBtn").addEventListener("click", () => {
  $("#inPoint").value = ($("#sourcePlayer").currentTime || 0).toFixed(1);
  updateWaveformOverlay();
});
$("#setOutBtn").addEventListener("click", () => {
  $("#outPoint").value = ($("#sourcePlayer").currentTime || 0).toFixed(1);
  updateWaveformOverlay();
});
$("#previewCutBtn").addEventListener("click", () => {
  const p = $("#sourcePlayer");
  const start = Math.max(0, Number($("#inPoint").value) || 0);
  const end = Math.max(start + 0.3, Number($("#outPoint").value) || start + 5);
  state.previewStopAt = end;
  p.currentTime = start;
  applySourcePreviewFx();
  p.play();
});

$("#addClipBtn").addEventListener("click", () => {
  const v = state.videos.find((x) => x.id === state.activeVideoId);
  if (!v) return toast("Pehle video select karo!");
  const start = Math.max(0, Number($("#inPoint").value) || 0);
  const end = Math.min(Number(v.duration) || 9999, Number($("#outPoint").value) || 0);
  if (end <= start + 0.3) return toast("Out point, In point se bada hona chahiye!");

  const clip = {
    id: uid(),
    video_id: v.id,
    label: `${v.title.slice(0, 18)} (${start.toFixed(0)}-${end.toFixed(0)}s)`,
    start: Number(start.toFixed(2)),
    end: Number(end.toFixed(2)),
    speed: Number($("#clipSpeed").value) || 1,
    orig_volume: Math.max(0, (Number($("#clipVol").value) || 0) / 100),
    flip_h: $("#clipFlip").checked,
  };
  state.timelineClips.push(clip);
  state.selected = { type: "clip", id: clip.id };
  renderAllStudio();
  saveDraft();
  toast(`Clip #${state.timelineClips.length} added! (${totalTimelineDuration().toFixed(1)}s total)`);
});

// --- Always-Visible Original Audio Bar ---
function renderAudioBar() {
  const pct = Math.round(state.masterVol * 100);
  $("#masterVol").value = pct;
  $("#masterVolLbl").textContent = pct === 0 ? "MUTED" : `${pct}%`;
  $("#autoDuckChk").checked = state.autoDuck;
  $$(".vol-preset").forEach((b) => {
    b.classList.toggle("active-pill", Number(b.dataset.vol) === pct);
  });
  applySourcePreviewFx();
}

$("#masterVol").addEventListener("input", (e) => {
  state.masterVol = Number(e.target.value) / 100;
  if (state.masterVol > 0) state.lastNonZeroVol = state.masterVol;
  renderAudioBar();
  saveDraft();
});
$$(".vol-preset").forEach((b) => {
  b.addEventListener("click", () => {
    state.masterVol = Number(b.dataset.vol) / 100;
    if (state.masterVol > 0) state.lastNonZeroVol = state.masterVol;
    renderAudioBar();
    saveDraft();
    toast(state.masterVol === 0 ? "Original audio MUTED 🔇" : `Original audio set to ${b.dataset.vol}%`);
  });
});
$("#autoDuckChk").addEventListener("change", (e) => {
  state.autoDuck = e.target.checked;
  saveDraft();
  toast(state.autoDuck ? "Auto-Duck ON (dips original during dub)" : "Auto-Duck OFF");
});

// --- LIVE COMPOSITE TIMELINE PLAYBACK ENGINE ---
function getAudioCtx() {
  if (!state.audioCtx) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (Ctx) state.audioCtx = new Ctx();
  }
  if (state.audioCtx && state.audioCtx.state === "suspended") {
    state.audioCtx.resume().catch(() => {});
  }
  return state.audioCtx;
}

function playBoostedAudio(key, url, volume, startOffsetSec = 0) {
  stopActiveAudio(key);
  const a = new Audio(url);
  a.crossOrigin = "anonymous";
  try {
    if (startOffsetSec > 0.05) a.currentTime = startOffsetSec;
  } catch (_) {}
  const ctx = getAudioCtx();
  if (ctx) {
    try {
      const src = ctx.createMediaElementSource(a);
      const gain = ctx.createGain();
      gain.gain.value = Math.max(0, Math.min(3, volume));
      src.connect(gain);
      gain.connect(ctx.destination);
      state.tlActiveAudios.set(key, { audio: a, gain, src });
    } catch (_) {
      a.volume = Math.max(0, Math.min(1, volume));
      state.tlActiveAudios.set(key, { audio: a });
    }
  } else {
    a.volume = Math.max(0, Math.min(1, volume));
    state.tlActiveAudios.set(key, { audio: a });
  }
  a.addEventListener("ended", () => state.tlActiveAudios.delete(key));
  a.play().catch(() => {});
}

function stopActiveAudio(key) {
  const entry = state.tlActiveAudios.get(key);
  if (!entry) return;
  try {
    entry.audio.pause();
    entry.audio.src = "";
  } catch (_) {}
  state.tlActiveAudios.delete(key);
}

function stopAllOverlayAudios() {
  for (const key of [...state.tlActiveAudios.keys()]) stopActiveAudio(key);
  state.tlFiredSfx.clear();
}

function isVoActiveAt(t) {
  return state.voEvents.some((vo) => t >= vo.at_sec && t < vo.at_sec + (Number(vo.duration) || 2));
}

function renderLiveTextOverlays(t) {
  const layer = $("#liveOverlayLayer");
  const active = state.textOverlays.filter((ov) => t >= ov.start_sec && t <= ov.end_sec);
  layer.innerHTML = active.map((ov) => `
    <div class="live-txt-banner pos-${ov.position} ${ov.bg_style}" style="color:${ov.color};">
      ${escapeHtml(ov.text)}
    </div>
  `).join("");
}

function syncPreviewFrame(t, isPlaying) {
  const spans = getClipSpans();
  const pv = $("#previewPlayer");
  const badge = $("#playerBadge");
  if (!spans.length) {
    badge.classList.add("hidden");
    return;
  }

  const total = spans[spans.length - 1].tEnd;
  const clamped = Math.max(0, Math.min(total - 0.02, t));
  const curSpan = spans.find((s) => clamped >= s.tStart && clamped < s.tEnd) || spans[spans.length - 1];
  const video = state.videos.find((v) => v.id === curSpan.clip.video_id);
  if (!video) return;

  const srcUrl = `/media/videos/${encodeURIComponent(video.filename)}`;
  const targetTime = curSpan.clip.start + (clamped - curSpan.tStart) * (curSpan.clip.speed || 1);

  if (state.tlActiveClipIdx !== curSpan.idx || !pv.src.endsWith(srcUrl)) {
    state.tlActiveClipIdx = curSpan.idx;
    if (!pv.src.endsWith(srcUrl)) pv.src = srcUrl;
    pv.currentTime = targetTime;
  } else if (!isPlaying || Math.abs(pv.currentTime - targetTime) > 0.35) {
    try { pv.currentTime = targetTime; } catch (_) {}
  }

  // Volume with per-clip + master + auto-ducking
  const ducked = state.autoDuck && isVoActiveAt(clamped) && state.masterVol > 0.001;
  const effVol = Math.max(0, Math.min(1, state.masterVol * (curSpan.clip.orig_volume ?? 1) * (ducked ? state.duckLevel : 1)));
  pv.volume = effVol;
  pv.muted = effVol <= 0.002;
  pv.playbackRate = Math.max(0.5, Math.min(2.5, curSpan.clip.speed || 1));
  pv.style.transform = curSpan.clip.flip_h ? "scaleX(-1)" : "";

  badge.classList.remove("hidden", "ducked", "muted");
  if (pv.muted) {
    badge.classList.add("muted");
    badge.textContent = `Clip #${curSpan.idx + 1} · MUTED`;
  } else if (ducked) {
    badge.classList.add("ducked");
    badge.textContent = `Clip #${curSpan.idx + 1} · DUCKED ${Math.round(effVol * 100)}%`;
  } else {
    badge.textContent = `Clip #${curSpan.idx + 1} · Orig ${Math.round(effVol * 100)}%${curSpan.clip.flip_h ? " · Mirror" : ""}`;
  }

  renderLiveTextOverlays(clamped);

  if (isPlaying) {
    if (pv.paused) pv.play().catch(() => {});
  } else {
    if (!pv.paused) pv.pause();
  }
}

function triggerAudiosDuringPlayback(prevT, curT) {
  // Fire SFX events crossed between prevT and curT
  for (const ev of state.sfxEvents) {
    if (state.tlFiredSfx.has(ev.id)) continue;
    if (ev.at_sec >= prevT - 0.08 && ev.at_sec <= curT + 0.04) {
      const s = state.sfx.find((x) => x.id === ev.sfx_id);
      if (s) {
        state.tlFiredSfx.add(ev.id);
        playBoostedAudio(`sfx_${ev.id}`, `/media/sfx/${encodeURIComponent(s.filename)}`, ev.volume ?? 1.2, 0);
      }
    }
  }
  // Keep VO tracks synced
  for (const voEv of state.voEvents) {
    const dur = Number(voEv.duration) || 2;
    const key = `vo_${voEv.id}`;
    const inRange = curT >= voEv.at_sec && curT < voEv.at_sec + dur;
    if (inRange && !state.tlActiveAudios.has(key)) {
      const vo = state.voiceovers.find((x) => x.id === voEv.voiceover_id);
      if (vo) {
        playBoostedAudio(key, `/media/voiceovers/${encodeURIComponent(vo.filename)}`, voEv.volume ?? 1.4, curT - voEv.at_sec);
      }
    } else if (!inRange && state.tlActiveAudios.has(key)) {
      stopActiveAudio(key);
    }
  }
}

function startTimelinePlayback() {
  if (!state.timelineClips.length) return toast("Pehle kam se kam 1 clip timeline me add karo!");
  if (state.playerMode !== "preview") setPlayerMode("preview");
  const total = totalTimelineDuration();
  if (state.playhead >= total - 0.1) state.playhead = 0;

  stopAllOverlayAudios();
  state.tlPlaying = true;
  state.tlLastTick = performance.now();
  state.tlActiveClipIdx = -1;
  $("#tlPlayBtn").textContent = "⏸ Pause";
  $("#topPreviewBtn").textContent = "⏸ Pause Preview";

  // Immediately fire any SFX right at playhead 0
  triggerAudiosDuringPlayback(state.playhead, state.playhead + 0.05);
  syncPreviewFrame(state.playhead, true);

  const tick = (now) => {
    if (!state.tlPlaying) return;
    const dt = Math.min(0.15, (now - state.tlLastTick) / 1000);
    state.tlLastTick = now;
    const prev = state.playhead;
    state.playhead += dt;
    const dur = totalTimelineDuration();
    if (state.playhead >= dur) {
      state.playhead = dur;
      updatePlayheadUI();
      stopTimelinePlayback();
      return;
    }
    triggerAudiosDuringPlayback(prev, state.playhead);
    syncPreviewFrame(state.playhead, true);
    updatePlayheadUI();
    state.tlRaf = requestAnimationFrame(tick);
  };
  state.tlRaf = requestAnimationFrame(tick);
}

function stopTimelinePlayback() {
  state.tlPlaying = false;
  if (state.tlRaf) cancelAnimationFrame(state.tlRaf);
  state.tlRaf = null;
  $("#previewPlayer").pause();
  stopAllOverlayAudios();
  $("#tlPlayBtn").textContent = "▶ Play Final";
  $("#topPreviewBtn").textContent = "▶ Preview Final";
}

function setPlayhead(sec, forcePreview = false) {
  const maxD = timelineScaleDuration();
  state.playhead = Math.max(0, Math.min(maxD, Number(sec) || 0));
  if (state.tlPlaying) {
    stopAllOverlayAudios();
    state.tlActiveClipIdx = -1;
    triggerAudiosDuringPlayback(state.playhead, state.playhead + 0.05);
  }
  if (forcePreview && state.timelineClips.length && state.playerMode !== "preview") {
    setPlayerMode("preview");
  }
  if (state.playerMode === "preview" && state.timelineClips.length) {
    syncPreviewFrame(state.playhead, state.tlPlaying);
  }
  updatePlayheadUI();
}

function updatePlayheadUI() {
  const scaleD = timelineScaleDuration();
  const totalD = totalTimelineDuration();
  const trackW = $("#trackVideo").clientWidth || 600;
  const x = LABEL_COL_PX + (state.playhead / scaleD) * trackW;
  $("#tlPlayhead").style.left = `${x}px`;
  $("#tlPlayheadCap").textContent = `${state.playhead.toFixed(1)}s`;
  $("#tlCurTime").textContent = fmtClock(state.playhead);
  $("#tlTotalTime").textContent = fmtClock(totalD);
  $("#sfxPlayheadLbl").textContent = `@ ${state.playhead.toFixed(1)}s`;
  $("#voPlayheadLbl").textContent = `@ ${state.playhead.toFixed(1)}s`;
  $("#txtPlayheadLbl").textContent = `@ ${state.playhead.toFixed(1)}s`;
}

// --- Auto Viral Moments (with "✓ Added" indicator!) ---
$("#detectBtn").addEventListener("click", async () => {
  const v = state.videos.find((x) => x.id === state.activeVideoId);
  if (!v) return toast("Load a video first!");
  const btn = $("#detectBtn");
  btn.disabled = true;
  $("#momentsList").innerHTML = `<p class="muted small-msg">Scanning energy &amp; reaction spikes...</p>`;
  try {
    const res = await api(`/api/videos/${v.id}/detect-moments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ clip_length: Number($("#detectLen").value) || 18, max_moments: 6 }),
    });
    state.momentsCache[v.id] = res.moments || [];
    renderMoments(state.momentsCache[v.id]);
  } catch (e) {
    $("#momentsList").innerHTML = `<p class="status-line error">${escapeHtml(e.message)}</p>`;
  } finally {
    btn.disabled = false;
  }
});

function isMomentAdded(videoId, start, end) {
  return state.timelineClips.some((c) => c.video_id === videoId && Math.abs(c.start - start) < 0.8 && Math.abs(c.end - end) < 0.8);
}

function renderMoments(list) {
  const vid = state.activeVideoId;
  if (!list?.length) {
    $("#momentsList").innerHTML = `<p class="muted small-msg">No moments found.</p>`;
    return;
  }
  $("#momentsList").innerHTML = list.map((m, idx) => {
    const added = isMomentAdded(vid, m.start, m.end);
    return `
      <div class="moment-row ${added ? "added" : ""}">
        <div style="display:flex;align-items:center;gap:9px;">
          <div class="moment-score">${m.score}%</div>
          <div>
            <div style="font-weight:700;font-size:0.82rem;">#${idx + 1} · ${fmtSec(m.start)} → ${fmtSec(m.end)} ${added ? `<span class="badge emerald">✓ Added</span>` : ""}</div>
            <div class="muted" style="font-size:0.72rem;">${escapeHtml(m.reason)}</div>
          </div>
        </div>
        <div style="display:flex;gap:5px;">
          <button class="btn ghost tiny" onclick="previewMoment(${m.start}, ${m.end})">▶</button>
          <button class="btn ${added ? "ghost" : "primary"} tiny" onclick="addMomentClip(${m.start}, ${m.end}, '${escapeHtml(m.reason)}')">${added ? "+ Again" : "+ Add"}</button>
        </div>
      </div>
    `;
  }).join("");
}

window.previewMoment = function (start, end) {
  setPlayerMode("source");
  $("#inPoint").value = Number(start).toFixed(1);
  $("#outPoint").value = Number(end).toFixed(1);
  updateWaveformOverlay();
  const p = $("#sourcePlayer");
  state.previewStopAt = end;
  p.currentTime = start;
  applySourcePreviewFx();
  p.play();
};

window.addMomentClip = function (start, end, reason) {
  const v = state.videos.find((x) => x.id === state.activeVideoId);
  if (!v) return;
  const clip = {
    id: uid(),
    video_id: v.id,
    label: `${reason.slice(0, 14)} (${start.toFixed(0)}-${end.toFixed(0)}s)`,
    start: Number(start),
    end: Number(end),
    speed: 1,
    orig_volume: 1,
    flip_h: false,
  };
  state.timelineClips.push(clip);
  state.selected = { type: "clip", id: clip.id };
  renderAllStudio();
  saveDraft();
  toast("Viral moment added!");
};

// --- SFX Vault (Section-wise) ---
function getCatMeta(catId) {
  return state.sfxCategories.find((c) => c.id === catId) || { id: catId, label: catId, emoji: "🔊", pixabay: "https://pixabay.com/sound-effects/" };
}

function renderSfxControls() {
  const pillsEl = $("#sfxCatPills");
  const selEl = $("#sfxUploadCat");
  const pixBtn = $("#pixabayPackBtn");
  if (!pillsEl || !selEl) return;

  const counts = { All: state.sfx.length };
  for (const s of state.sfx) counts[s.tag] = (counts[s.tag] || 0) + 1;

  const allPill = `<button class="cat-pill ${state.activeSfxCat === "All" ? "active" : ""}" onclick="setSfxCat('All')">All (${counts.All})</button>`;
  pillsEl.innerHTML = allPill + state.sfxCategories.map((c) => {
    const cnt = counts[c.id] || 0;
    return `<button class="cat-pill ${state.activeSfxCat === c.id ? "active" : ""}" onclick="setSfxCat('${c.id}')">${c.emoji} ${escapeHtml(c.label)} (${cnt})</button>`;
  }).join("");

  const curUpload = selEl.value || (state.activeSfxCat !== "All" ? state.activeSfxCat : "Fart");
  selEl.innerHTML = state.sfxCategories.map((c) =>
    `<option value="${c.id}" ${c.id === curUpload ? "selected" : ""}>${c.emoji} ${escapeHtml(c.label)}</option>`
  ).join("");

  if (state.activeSfxCat !== "All") {
    const m = getCatMeta(state.activeSfxCat);
    pixBtn.href = m.pixabay;
    pixBtn.textContent = `${m.label} Pack ↗`;
  } else {
    pixBtn.href = "https://pixabay.com/sound-effects/search/memes/";
    pixBtn.textContent = "Pixabay ↗";
  }
}

window.setSfxCat = function (catId) {
  state.activeSfxCat = catId;
  if (catId !== "All" && $("#sfxUploadCat")) $("#sfxUploadCat").value = catId;
  renderSfxBoard();
};

window.moveSfxCat = async function (sfxId, newTag) {
  try {
    const updated = await api(`/api/sfx/${sfxId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tag: newTag }),
    });
    state.sfx = state.sfx.map((x) => x.id === sfxId ? updated : x);
    renderSfxBoard();
    toast(`Moved to ${newTag}`);
  } catch (err) {
    toast(err.message);
  }
};

function renderSfxBoard() {
  renderSfxControls();
  const board = $("#sfxBoard");
  const q = state.sfxSearch.trim().toLowerCase();
  const filtered = state.sfx.filter((s) => {
    const catOk = state.activeSfxCat === "All" || s.tag === state.activeSfxCat;
    const qOk = !q || s.name.toLowerCase().includes(q) || (s.tag || "").toLowerCase().includes(q);
    return catOk && qOk;
  });

  if (!filtered.length) {
    board.innerHTML = `<p class="muted small-msg" style="grid-column:1/-1;">Is section me koi matching sound nahi hai. <strong>+ Batch Add MP3/WAV</strong> se Pixabay se download ki hui sounds add karo!</p>`;
    return;
  }

  board.innerHTML = filtered.map((s) => {
    const m = getCatMeta(s.tag);
    return `
      <div class="sfx-card">
        <div class="sfx-card-head">
          <div style="min-width:0;">
            <div class="sfx-name">${escapeHtml(s.name)}</div>
            <div class="muted" style="font-size:0.69rem;display:flex;align-items:center;gap:4px;flex-wrap:wrap;margin-top:2px;">
              <span class="badge amber">${m.emoji} ${escapeHtml(m.label)}</span>
              <span>${fmtSec(s.duration)}</span>
            </div>
          </div>
          ${!s.builtin ? `<button class="btn danger ghost tiny" onclick="deleteSfx('${s.id}')" title="Delete custom sound">✕</button>` : ""}
        </div>
        <div class="sfx-actions">
          <button class="btn ghost tiny" onclick="playSfx('${encodeURIComponent(s.filename)}')" title="Preview sound">▶</button>
          <button class="btn primary tiny" style="flex:1;" onclick="dropSfxAtPlayhead('${s.id}')">+ Drop @ PH</button>
          ${!s.builtin ? `<select class="sfx-cat-sel" title="Move section" onchange="moveSfxCat('${s.id}', this.value)">${state.sfxCategories.map((c) => `<option value="${c.id}" ${c.id === s.tag ? "selected" : ""}>${c.emoji}</option>`).join("")}</select>` : ""}
        </div>
      </div>
    `;
  }).join("");
}

window.playSfx = function (filename) {
  if (state.sfxAudioPreview) state.sfxAudioPreview.pause();
  const a = new Audio(`/media/sfx/${filename}`);
  state.sfxAudioPreview = a;
  a.play().catch(() => {});
};

window.dropSfxAtPlayhead = function (sfxId) {
  const s = state.sfx.find((x) => x.id === sfxId);
  if (!s) return;
  const at = Number(state.playhead.toFixed(1));
  const vol = Math.max(0.1, (Number($("#sfxDropVol").value) || 120) / 100);
  const ev = { id: uid(), sfx_id: s.id, name: s.name, at_sec: at, volume: vol };
  state.sfxEvents.push(ev);
  state.selected = { type: "sfx", id: ev.id };
  window.playSfx(encodeURIComponent(s.filename));
  renderAllStudio();
  saveDraft();
  toast(`Pinned "${s.name}" @ ${at.toFixed(1)}s`);
};

window.deleteSfx = async function (id) {
  await api(`/api/sfx/${id}`, { method: "DELETE" });
  state.sfx = state.sfx.filter((x) => x.id !== id);
  state.sfxEvents = state.sfxEvents.filter((e) => e.sfx_id !== id);
  renderSfxBoard();
  renderAllStudio();
  saveDraft();
};

$("#sfxSearch").addEventListener("input", (e) => {
  state.sfxSearch = e.target.value;
  renderSfxBoard();
});

$("#uploadSfxInput").addEventListener("change", async (e) => {
  const files = [...(e.target.files || [])];
  if (!files.length) return;
  const tag = $("#sfxUploadCat").value || (state.activeSfxCat !== "All" ? state.activeSfxCat : "Custom");
  const fd = new FormData();
  for (const f of files) fd.append("files", f);
  fd.append("tag", tag);
  setStatus("#sfxStatus", `Uploading ${files.length} sound(s) into ${tag}...`);
  try {
    const res = await api("/api/sfx/upload-batch", { method: "POST", body: fd });
    if (res.added?.length) {
      state.sfx.unshift(...res.added);
      state.activeSfxCat = tag;
      renderSfxBoard();
      setStatus("#sfxStatus", `Added ${res.count} sound(s) to ${tag}!`, "ok");
      toast(`${res.count} SFX added to ${tag} vault`);
    }
    if (res.errors?.length) {
      setStatus("#sfxStatus", `Added ${res.count}, skipped ${res.errors.length}`, "error");
    }
    e.target.value = "";
  } catch (err) {
    setStatus("#sfxStatus", err.message, "error");
  }
});

// --- Audio Recording (Voiceover Dub & Custom SFX) ---
async function toggleRecord(mode, btnEl, statusSel) {
  if (state.recorder && state.recorder.state === "recording") {
    state.recorder.stop();
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    return setStatus(statusSel, "Mic recording not supported.", "error");
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus" : "audio/webm";
    const rec = new MediaRecorder(stream, { mimeType: mime });
    state.recChunks = [];
    state.recMode = mode;
    state.recStartAt = Number(state.playhead.toFixed(1));
    state.recorder = rec;

    // Optional live video sync while recording dub!
    const syncVideo = mode === "vo" && $("#voSyncPlay").checked && state.timelineClips.length > 0;
    const prevMasterVol = state.masterVol;
    if (syncVideo) {
      setPlayerMode("preview");
      state.masterVol = 0; // avoid mic feedback while speaking!
      startTimelinePlayback();
    }

    rec.ondataavailable = (ev) => { if (ev.data.size > 0) state.recChunks.push(ev.data); };
    rec.onstop = async () => {
      clearInterval(state.recInterval);
      stream.getTracks().forEach((t) => t.stop());
      if (syncVideo) {
        stopTimelinePlayback();
        state.masterVol = prevMasterVol;
        renderAudioBar();
      }
      btnEl.classList.remove("recording");
      btnEl.textContent = mode === "vo" ? "● Start Recording" : "● Record SFX";
      const blob = new Blob(state.recChunks, { type: "audio/webm" });
      const fd = new FormData();
      if (mode === "vo") {
        const name = $("#voNameInput").value.trim() || `Hindi Dub @${state.recStartAt}s`;
        fd.append("file", blob, "voiceover.webm");
        fd.append("name", name);
        setStatus(statusSel, "Saving dub...");
        try {
          const entry = await api("/api/voiceovers/upload", { method: "POST", body: fd });
          state.voiceovers.unshift(entry);
          $("#voNameInput").value = "";
          const voEv = {
            id: uid(),
            voiceover_id: entry.id,
            name: entry.name,
            duration: entry.duration,
            at_sec: state.recStartAt,
            volume: Math.max(0.1, (Number($("#voDropVol").value) || 150) / 100),
          };
          state.voEvents.push(voEv);
          state.selected = { type: "vo", id: voEv.id };
          renderVoiceoverLibrary();
          renderAllStudio();
          saveDraft();
          setStatus(statusSel, `Placed "${entry.name}" @ ${state.recStartAt}s (${fmtSec(entry.duration)})`, "ok");
        } catch (err) {
          setStatus(statusSel, err.message, "error");
        }
      } else {
        const defaultTag = state.activeSfxCat !== "All" ? state.activeSfxCat : "Custom";
        const label = prompt(`Name for this SFX (saves to ${defaultTag})?`, "My Reaction") || "My Reaction";
        fd.append("file", blob, "sfx.webm");
        fd.append("name", label);
        fd.append("tag", defaultTag);
        try {
          const entry = await api("/api/sfx/upload", { method: "POST", body: fd });
          state.sfx.unshift(entry);
          renderSfxBoard();
          setStatus(statusSel, `Saved to ${defaultTag}: ${entry.name}`, "ok");
        } catch (err) {
          setStatus(statusSel, err.message, "error");
        }
      }
      state.recSeconds = 0;
      $("#voTimer").textContent = "00:00";
    };

    rec.start();
    btnEl.classList.add("recording");
    btnEl.textContent = "■ Stop";
    state.recSeconds = 0;
    setStatus(statusSel, mode === "vo" ? `Recording dub from ${state.recStartAt}s...` : "Recording SFX...");
    state.recInterval = setInterval(() => {
      state.recSeconds += 1;
      const m = String(Math.floor(state.recSeconds / 60)).padStart(2, "0");
      const s = String(state.recSeconds % 60).padStart(2, "0");
      if (mode === "vo") $("#voTimer").textContent = `${m}:${s}`;
    }, 1000);
  } catch (err) {
    setStatus(statusSel, `Mic error: ${err.message}`, "error");
  }
}

$("#recordSfxBtn").addEventListener("click", (e) => toggleRecord("sfx", e.currentTarget, "#sfxStatus"));
$("#recordVoBtn").addEventListener("click", (e) => toggleRecord("vo", e.currentTarget, "#voStatus"));

// --- Voiceover Library ---
function renderVoiceoverLibrary() {
  const el = $("#voLibraryList");
  if (!state.voiceovers.length) {
    el.innerHTML = `<p class="muted small-msg">No saved voiceovers yet.</p>`;
    return;
  }
  el.innerHTML = state.voiceovers.map((vo) => `
    <div class="list-item">
      <div class="list-item-top">
        <span class="list-item-title">🎙 ${escapeHtml(vo.name)} <span class="badge emerald">${fmtSec(vo.duration)}</span></span>
        <div style="display:flex;gap:4px;">
          <button class="btn ghost tiny" onclick="playVo('${encodeURIComponent(vo.filename)}')">▶</button>
          <button class="btn primary tiny" onclick="addVoAtPlayhead('${vo.id}')">+ @ PH</button>
          <button class="btn danger ghost tiny" onclick="deleteVo('${vo.id}')">✕</button>
        </div>
      </div>
    </div>
  `).join("");
}

window.playVo = function (filename) {
  if (state.sfxAudioPreview) state.sfxAudioPreview.pause();
  const a = new Audio(`/media/voiceovers/${filename}`);
  state.sfxAudioPreview = a;
  a.play().catch(() => {});
};
window.addVoAtPlayhead = function (voId) {
  const vo = state.voiceovers.find((x) => x.id === voId);
  if (!vo) return;
  const ev = {
    id: uid(),
    voiceover_id: vo.id,
    name: vo.name,
    duration: vo.duration,
    at_sec: Number(state.playhead.toFixed(1)),
    volume: Math.max(0.1, (Number($("#voDropVol").value) || 150) / 100),
  };
  state.voEvents.push(ev);
  state.selected = { type: "vo", id: ev.id };
  renderAllStudio();
  saveDraft();
  toast(`Dub placed @ ${ev.at_sec.toFixed(1)}s`);
};
window.deleteVo = async function (id) {
  await api(`/api/voiceovers/${id}`, { method: "DELETE" });
  state.voiceovers = state.voiceovers.filter((x) => x.id !== id);
  state.voEvents = state.voEvents.filter((e) => e.voiceover_id !== id);
  renderVoiceoverLibrary();
  renderAllStudio();
  saveDraft();
};

$("#uploadVoInput").addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  fd.append("name", $("#voNameInput").value.trim() || file.name.replace(/\.[^.]+$/, ""));
  try {
    const entry = await api("/api/voiceovers/upload", { method: "POST", body: fd });
    state.voiceovers.unshift(entry);
    $("#voNameInput").value = "";
    renderVoiceoverLibrary();
    setStatus("#voStatus", `Uploaded: ${entry.name}`, "ok");
    e.target.value = "";
  } catch (err) {
    setStatus("#voStatus", err.message, "error");
  }
});

// --- Text Hook Overlays ---
$$(".txt-preset").forEach((b) => {
  b.addEventListener("click", () => {
    $("#txtContent").value = b.dataset.text;
    $("#txtStyle").value = b.dataset.style;
    $("#txtColor").value = b.dataset.color;
  });
});

$("#addTextBtn").addEventListener("click", () => {
  const text = $("#txtContent").value.trim();
  if (!text) return toast("Text likho pehle!");
  const start_sec = Number(state.playhead.toFixed(1));
  const dur = Math.max(0.5, Number($("#txtDur").value) || 4);
  const ov = {
    id: uid(),
    text,
    start_sec,
    end_sec: Number((start_sec + dur).toFixed(1)),
    position: $("#txtPos").value,
    bg_style: $("#txtStyle").value,
    color: $("#txtColor").value,
    font_size: Number($("#txtSize").value) || 58,
  };
  state.textOverlays.push(ov);
  state.selected = { type: "text", id: ov.id };
  $("#txtContent").value = "";
  renderAllStudio();
  saveDraft();
  toast(`Banner added @ ${start_sec.toFixed(1)}s`);
});

function renderTextQuickList() {
  const el = $("#textQuickList");
  if (!state.textOverlays.length) {
    el.innerHTML = `<p class="muted small-msg">No text banners added yet.</p>`;
    return;
  }
  el.innerHTML = state.textOverlays.map((t) => `
    <div class="list-item">
      <div class="list-item-top">
        <span class="list-item-title">"${escapeHtml(t.text)}" <span class="badge cyan">${t.start_sec}–${t.end_sec}s</span></span>
        <div style="display:flex;gap:4px;">
          <button class="btn ghost tiny" onclick="selectItem('text','${t.id}')">Edit</button>
          <button class="btn danger ghost tiny" onclick="deleteSelectedDirect('text','${t.id}')">✕</button>
        </div>
      </div>
    </div>
  `).join("");
}

// --- MULTI-TRACK INTERACTIVE TIMELINE ---
function renderTimeline() {
  const scaleD = timelineScaleDuration();
  $("#tlCanvas").style.width = `${Math.max(100, state.tlZoom * 100)}%`;

  // Time Ruler ticks
  const step = scaleD <= 15 ? 1 : scaleD <= 40 ? 2 : scaleD <= 90 ? 5 : 10;
  let ticks = "";
  for (let s = 0; s <= Math.ceil(scaleD); s += step) {
    const pct = (s / scaleD) * 100;
    if (pct > 100) break;
    ticks += `<div class="ruler-tick" style="left:${pct}%;">${s}s</div>`;
  }
  $("#tlRuler").innerHTML = ticks;

  // VID Track
  const spans = getClipSpans();
  if (!spans.length) {
    $("#trackVideo").innerHTML = `<div class="tl-empty-hint">1. Upar Source Clip se + Add Clip dabao ya ✨ Moments se add karo → merged clips yahan dikhenge</div>`;
  } else {
    $("#trackVideo").innerHTML = spans.map((sp) => {
      const left = (sp.tStart / scaleD) * 100;
      const width = Math.max(2, (sp.dur / scaleD) * 100);
      const isSel = state.selected?.type === "clip" && state.selected?.id === sp.clip.id;
      const isMuted = sp.clip.orig_volume <= 0.001 || state.masterVol <= 0.001;
      const tags = `${isMuted ? "🔇 " : ""}${sp.clip.flip_h ? "⇄ " : ""}${sp.clip.speed !== 1 ? `${sp.clip.speed}× ` : ""}`;
      return `<div class="tl-block vid ${isSel ? "selected" : ""} ${isMuted ? "muted-clip" : ""}"
        style="left:${left}%;width:${width}%;"
        data-kind="clip" data-id="${sp.clip.id}"
        title="#${sp.idx + 1} ${escapeHtml(sp.clip.label)} (${sp.dur.toFixed(1)}s)">
        #${sp.idx + 1} ${tags}${escapeHtml(sp.clip.label)}
      </div>`;
    }).join("");
  }

  // DUB Track (draggable)
  $("#trackVo").innerHTML = state.voEvents.length
    ? state.voEvents.map((e) => {
        const left = (e.at_sec / scaleD) * 100;
        const width = Math.max(3, ((Number(e.duration) || 2) / scaleD) * 100);
        const isSel = state.selected?.type === "vo" && state.selected?.id === e.id;
        return `<div class="tl-block vo ${isSel ? "selected" : ""}"
          style="left:${Math.min(97, left)}%;width:${Math.min(100 - left, width)}%;"
          data-kind="vo" data-id="${e.id}" data-drag="true"
          title="Drag to move · ${escapeHtml(e.name)} @ ${e.at_sec}s">
          🎙 ${escapeHtml(e.name)} (${e.at_sec.toFixed(1)}s)
        </div>`;
      }).join("")
    : `<div class="tl-empty-hint">Dub tab se voiceover record/add karo</div>`;

  // SFX Track (draggable!)
  $("#trackSfx").innerHTML = state.sfxEvents.length
    ? state.sfxEvents.map((e) => {
        const left = (e.at_sec / scaleD) * 100;
        const sfxObj = state.sfx.find((x) => x.id === e.sfx_id);
        const durW = Math.max(4, (((sfxObj?.duration || 1.2) / scaleD) * 100));
        const isSel = state.selected?.type === "sfx" && state.selected?.id === e.id;
        return `<div class="tl-block sfx ${isSel ? "selected" : ""}"
          style="left:${Math.min(94, left)}%;width:${Math.min(100 - left, Math.max(durW, 6))}%;"
          data-kind="sfx" data-id="${e.id}" data-drag="true"
          title="Drag to move · ${escapeHtml(e.name)} @ ${e.at_sec}s">
          🔊 ${escapeHtml(e.name.split(" ")[0])} ${e.at_sec.toFixed(1)}s
        </div>`;
      }).join("")
    : `<div class="tl-empty-hint">SFX tab se "HAAA?!", "Faat", "Laugh" drop karke yahan drag karo</div>`;

  // TXT Track (draggable!)
  $("#trackText").innerHTML = state.textOverlays.length
    ? state.textOverlays.map((t) => {
        const left = (t.start_sec / scaleD) * 100;
        const width = Math.max(4, ((t.end_sec - t.start_sec) / scaleD) * 100);
        const isSel = state.selected?.type === "text" && state.selected?.id === t.id;
        return `<div class="tl-block txt ${isSel ? "selected" : ""}"
          style="left:${Math.min(95, left)}%;width:${Math.min(100 - left, width)}%;"
          data-kind="text" data-id="${t.id}" data-drag="true"
          title="Drag to move · ${escapeHtml(t.text)} (${t.start_sec}–${t.end_sec}s)">
          T ${escapeHtml(t.text)}
        </div>`;
      }).join("")
    : `<div class="tl-empty-hint">Text tab se hook banner add karo</div>`;

  // Wire block clicks & drag-to-move
  $$(".tl-block").forEach((el) => {
    el.addEventListener("pointerdown", (ev) => {
      ev.stopPropagation();
      const kind = el.dataset.kind;
      const id = el.dataset.id;
      window.selectItem(kind, id, false);

      if (kind === "sfx") {
        const e = state.sfxEvents.find((x) => x.id === id);
        const s = e && state.sfx.find((x) => x.id === e.sfx_id);
        if (s) window.playSfx(encodeURIComponent(s.filename));
      }
      if (kind === "clip") {
        const sp = getClipSpans().find((x) => x.clip.id === id);
        if (sp) setPlayhead(sp.tStart, true);
        return;
      }

      // Horizontal drag for SFX, VO, Text blocks!
      const startX = ev.clientX;
      const trackW = el.parentElement.clientWidth || 600;
      const sd = timelineScaleDuration();
      const obj = kind === "sfx"
        ? state.sfxEvents.find((x) => x.id === id)
        : kind === "vo"
        ? state.voEvents.find((x) => x.id === id)
        : state.textOverlays.find((x) => x.id === id);
      if (!obj) return;
      const origAt = kind === "text" ? obj.start_sec : obj.at_sec;
      const textDur = kind === "text" ? (obj.end_sec - obj.start_sec) : 0;
      let moved = false;

      const onMove = (mv) => {
        const dx = mv.clientX - startX;
        if (Math.abs(dx) > 3) moved = true;
        const deltaSec = (dx / trackW) * sd;
        const nextAt = Math.max(0, Math.min(sd - 0.2, Math.round((origAt + deltaSec) * 10) / 10));
        if (kind === "text") {
          obj.start_sec = nextAt;
          obj.end_sec = Math.round((nextAt + textDur) * 10) / 10;
        } else {
          obj.at_sec = nextAt;
        }
        el.style.left = `${Math.min(96, (nextAt / sd) * 100)}%`;
        renderSelectedInspector();
      };
      const onUp = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
        if (moved) {
          saveDraft();
          renderTimeline();
          renderTextQuickList();
          if (state.playerMode === "preview") syncPreviewFrame(state.playhead, state.tlPlaying);
          toast(`Moved to ${kind === "text" ? obj.start_sec : obj.at_sec}s`);
        }
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
    });
  });

  updatePlayheadUI();
}

// Click/Drag Ruler to scrub Playhead
let scrubbingRuler = false;
function scrubFromClientX(clientX) {
  const rect = $("#tlRuler").getBoundingClientRect();
  const frac = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
  setPlayhead(frac * timelineScaleDuration(), true);
}
$("#tlRuler").addEventListener("pointerdown", (e) => {
  scrubbingRuler = true;
  scrubFromClientX(e.clientX);
});
window.addEventListener("pointermove", (e) => {
  if (scrubbingRuler) scrubFromClientX(e.clientX);
});
window.addEventListener("pointerup", () => { scrubbingRuler = false; });

// Timeline Toolbar Controls
$("#tlPlayBtn").addEventListener("click", () => state.tlPlaying ? stopTimelinePlayback() : startTimelinePlayback());
$("#topPreviewBtn").addEventListener("click", () => {
  switchTab("studio");
  state.tlPlaying ? stopTimelinePlayback() : startTimelinePlayback();
});
$("#tlJumpStartBtn").addEventListener("click", () => setPlayhead(0, true));
$("#tlJumpPrevBtn").addEventListener("click", () => setPlayhead(state.playhead - 0.5, true));
$("#tlJumpNextBtn").addEventListener("click", () => setPlayhead(state.playhead + 0.5, true));
$("#tlZoom").addEventListener("change", (e) => {
  state.tlZoom = Number(e.target.value) || 1;
  renderTimeline();
});

$("#tlSplitBtn").addEventListener("click", () => {
  const spans = getClipSpans();
  const target = spans.find((s) => state.playhead > s.tStart + 0.4 && state.playhead < s.tEnd - 0.4);
  if (!target) return toast("Playhead ko kisi clip ke beech me rakho Split karne ke liye!");
  const c = target.clip;
  const splitSrc = c.start + (state.playhead - target.tStart) * (c.speed || 1);
  const clipB = {
    ...c,
    id: uid(),
    label: `${c.label.split(" ")[0]} (part 2)`,
    start: Number(splitSrc.toFixed(2)),
  };
  c.end = Number(splitSrc.toFixed(2));
  state.timelineClips.splice(target.idx + 1, 0, clipB);
  state.selected = { type: "clip", id: clipB.id };
  renderAllStudio();
  saveDraft();
  toast("Clip split ho gaya! Beech me SFX ya Dub daal sakte ho.");
});

$("#clearTimelineBtn").addEventListener("click", () => {
  if (!state.timelineClips.length && !state.sfxEvents.length && !state.voEvents.length) return;
  if (!confirm("Clear entire timeline (clips, SFX, dub & text)?")) return;
  stopTimelinePlayback();
  state.timelineClips = [];
  state.sfxEvents = [];
  state.voEvents = [];
  state.textOverlays = [];
  state.selected = null;
  state.playhead = 0;
  renderAllStudio();
  saveDraft();
});

// --- Selected Item Inspector ---
window.selectItem = function (type, id, openTab = true) {
  state.selected = { type, id };
  renderTimeline();
  renderSelectedInspector();
  if (openTab) switchSubtab("selected");
};

window.deleteSelectedDirect = function (type, id) {
  if (type === "clip") state.timelineClips = state.timelineClips.filter((x) => x.id !== id);
  if (type === "sfx") state.sfxEvents = state.sfxEvents.filter((x) => x.id !== id);
  if (type === "vo") state.voEvents = state.voEvents.filter((x) => x.id !== id);
  if (type === "text") state.textOverlays = state.textOverlays.filter((x) => x.id !== id);
  if (state.selected?.type === type && state.selected?.id === id) state.selected = null;
  renderAllStudio();
  saveDraft();
};

window.moveSelectedClip = function (id, dir) {
  const idx = state.timelineClips.findIndex((c) => c.id === id);
  const ni = idx + dir;
  if (idx < 0 || ni < 0 || ni >= state.timelineClips.length) return;
  [state.timelineClips[idx], state.timelineClips[ni]] = [state.timelineClips[ni], state.timelineClips[idx]];
  renderAllStudio();
  saveDraft();
};

function renderSelectedInspector() {
  const box = $("#selectedInspector");
  if (!state.selected) {
    box.innerHTML = `<p class="muted small-msg">Neeche timeline pe kisi bhi <strong>Clip</strong>, <strong>SFX</strong>, <strong>Dub</strong>, ya <strong>Text</strong> block pe click karo.</p>`;
    return;
  }
  const { type, id } = state.selected;

  if (type === "clip") {
    const idx = state.timelineClips.findIndex((x) => x.id === id);
    const c = state.timelineClips[idx];
    if (!c) { state.selected = null; return renderSelectedInspector(); }
    box.innerHTML = `
      <div class="sel-panel">
        <div><span class="badge">Clip #${idx + 1}</span> <strong>${escapeHtml(c.label)}</strong></div>
        <div class="sel-grid">
          <label>Start (s)<input type="number" step="0.1" value="${c.start}" onchange="patchItem('clip','${id}','start',this.value)" /></label>
          <label>End (s)<input type="number" step="0.1" value="${c.end}" onchange="patchItem('clip','${id}','end',this.value)" /></label>
          <label>Speed<input type="number" step="0.05" min="0.5" max="2.5" value="${c.speed}" onchange="patchItem('clip','${id}','speed',this.value)" /></label>
          <label>Clip Volume %<input type="number" step="10" min="0" max="200" value="${Math.round(c.orig_volume * 100)}" onchange="patchItem('clip','${id}','orig_volume',this.value/100)" /></label>
        </div>
        <label class="checkbox-label"><input type="checkbox" ${c.flip_h ? "checked" : ""} onchange="patchItem('clip','${id}','flip_h',this.checked)" /> Mirror / Flip Horizontally</label>
        <div class="sel-actions">
          <button class="btn ghost tiny" onclick="patchItem('clip','${id}','orig_volume',0)">🔇 Mute This Clip</button>
          <button class="btn ghost tiny" onclick="moveSelectedClip('${id}',-1)" ${idx === 0 ? "disabled" : ""}>← Move Left</button>
          <button class="btn ghost tiny" onclick="moveSelectedClip('${id}',1)" ${idx === state.timelineClips.length - 1 ? "disabled" : ""}>Move Right →</button>
          <button class="btn danger ghost tiny" onclick="deleteSelectedDirect('clip','${id}')">Delete Clip</button>
        </div>
      </div>
    `;
  } else if (type === "sfx") {
    const e = state.sfxEvents.find((x) => x.id === id);
    if (!e) { state.selected = null; return renderSelectedInspector(); }
    box.innerHTML = `
      <div class="sel-panel">
        <div><span class="badge amber">SFX</span> <strong>${escapeHtml(e.name)}</strong></div>
        <div class="sel-grid">
          <label>Play at (s)<input type="number" step="0.1" min="0" value="${e.at_sec}" onchange="patchItem('sfx','${id}','at_sec',this.value)" /></label>
          <label>Volume %<input type="number" step="10" min="10" max="250" value="${Math.round(e.volume * 100)}" onchange="patchItem('sfx','${id}','volume',this.value/100)" /></label>
        </div>
        <div class="sel-actions">
          <button class="btn ghost tiny" onclick="patchItem('sfx','${id}','at_sec',state.playhead.toFixed(1))">Snap to Playhead</button>
          <button class="btn danger ghost tiny" onclick="deleteSelectedDirect('sfx','${id}')">Remove SFX</button>
        </div>
      </div>
    `;
  } else if (type === "vo") {
    const e = state.voEvents.find((x) => x.id === id);
    if (!e) { state.selected = null; return renderSelectedInspector(); }
    box.innerHTML = `
      <div class="sel-panel">
        <div><span class="badge emerald">Dub</span> <strong>${escapeHtml(e.name)}</strong> (${fmtSec(e.duration)})</div>
        <div class="sel-grid">
          <label>Start at (s)<input type="number" step="0.1" min="0" value="${e.at_sec}" onchange="patchItem('vo','${id}','at_sec',this.value)" /></label>
          <label>Volume %<input type="number" step="10" min="10" max="300" value="${Math.round(e.volume * 100)}" onchange="patchItem('vo','${id}','volume',this.value/100)" /></label>
        </div>
        <div class="sel-actions">
          <button class="btn ghost tiny" onclick="patchItem('vo','${id}','at_sec',state.playhead.toFixed(1))">Snap to Playhead</button>
          <button class="btn danger ghost tiny" onclick="deleteSelectedDirect('vo','${id}')">Remove Dub</button>
        </div>
      </div>
    `;
  } else if (type === "text") {
    const t = state.textOverlays.find((x) => x.id === id);
    if (!t) { state.selected = null; return renderSelectedInspector(); }
    box.innerHTML = `
      <div class="sel-panel">
        <div><span class="badge cyan">Text Banner</span></div>
        <input type="text" value="${escapeHtml(t.text)}" onchange="patchItem('text','${id}','text',this.value)" />
        <div class="sel-grid">
          <label>Start (s)<input type="number" step="0.1" min="0" value="${t.start_sec}" onchange="patchItem('text','${id}','start_sec',this.value)" /></label>
          <label>End (s)<input type="number" step="0.1" min="0.3" value="${t.end_sec}" onchange="patchItem('text','${id}','end_sec',this.value)" /></label>
          <label>Position<select onchange="patchItem('text','${id}','position',this.value)">
            <option value="top" ${t.position === "top" ? "selected" : ""}>Top</option>
            <option value="center" ${t.position === "center" ? "selected" : ""}>Center</option>
            <option value="bottom" ${t.position === "bottom" ? "selected" : ""}>Bottom</option>
          </select></label>
          <label>Style<select onchange="patchItem('text','${id}','bg_style',this.value)">
            <option value="pill_yellow" ${t.bg_style === "pill_yellow" ? "selected" : ""}>Yellow Box</option>
            <option value="pill_dark" ${t.bg_style === "pill_dark" ? "selected" : ""}>Dark Pill</option>
            <option value="pill_red" ${t.bg_style === "pill_red" ? "selected" : ""}>Red Alert</option>
            <option value="outline" ${t.bg_style === "outline" ? "selected" : ""}>Outline</option>
          </select></label>
        </div>
        <div class="sel-actions">
          <button class="btn danger ghost tiny" onclick="deleteSelectedDirect('text','${id}')">Remove Banner</button>
        </div>
      </div>
    `;
  }
}

window.patchItem = function (type, id, key, val) {
  const arr = type === "clip" ? state.timelineClips : type === "sfx" ? state.sfxEvents : type === "vo" ? state.voEvents : state.textOverlays;
  const obj = arr.find((x) => x.id === id);
  if (!obj) return;
  if (key === "flip_h") obj[key] = Boolean(val);
  else if (["text", "position", "bg_style", "color"].includes(key)) obj[key] = String(val);
  else obj[key] = Number(val);
  renderAllStudio();
  saveDraft();
};

function renderAllStudio() {
  renderTimeline();
  renderSelectedInspector();
  renderTextQuickList();
  renderVideos();
  if (state.activeVideoId && state.momentsCache[state.activeVideoId]) renderMoments(state.momentsCache[state.activeVideoId]);
  if (state.playerMode === "preview") {
    $("#playerEmpty").classList.toggle("hidden", state.timelineClips.length > 0);
    if (state.timelineClips.length) syncPreviewFrame(state.playhead, state.tlPlaying);
  }
  updateStats();
}

function updateStats() {
  const cCount = state.timelineClips.length;
  $("#statClips").textContent = cCount;
  $("#modeClipCount").textContent = cCount;
  $("#statSfx").textContent = state.sfxEvents.length;
  $("#statVo").textContent = state.voEvents.length;
  $("#statDuration").textContent = fmtSec(totalTimelineDuration());
  $("#exportsBadge").textContent = state.exports.length;
}

// --- Exports ---
function renderExportSummary() {
  const d = totalTimelineDuration();
  $("#exportSummary").innerHTML = `
    <div><strong>Merged Clips:</strong> ${state.timelineClips.length} (${fmtSec(d)} total)</div>
    <div><strong>Original Audio:</strong> ${state.masterVol === 0 ? "MUTED (0%)" : `${Math.round(state.masterVol * 100)}%`} ${state.autoDuck ? "· Auto-Duck ON" : ""}</div>
    <div><strong>SFX Pins:</strong> ${state.sfxEvents.length} sound effects</div>
    <div><strong>Voiceover Dub Tracks:</strong> ${state.voEvents.length}</div>
    <div><strong>Text Hook Banners:</strong> ${state.textOverlays.length}</div>
  `;
}

function renderExports() {
  const list = $("#exportsList");
  if (!state.exports.length) {
    list.innerHTML = `<p class="muted">No exports yet. Timeline bana ke Render dabao!</p>`;
    return;
  }
  list.innerHTML = state.exports.map((ex) => `
    <div class="export-card">
      <video src="/media/exports/${encodeURIComponent(ex.filename)}" controls preload="metadata"></video>
      <div style="font-weight:700;font-size:0.88rem;">${escapeHtml(ex.title)}</div>
      <div class="video-meta">
        <span class="badge">${escapeHtml(ex.aspect)}</span>
        <span>${fmtSec(ex.duration)}</span>
        <span>${ex.size_mb} MB</span>
        <span>${ex.clips_count}c · ${ex.sfx_count}s · ${ex.voiceover_count}d</span>
      </div>
      <div style="display:flex;gap:6px;">
        <a class="btn primary small" style="flex:1;text-decoration:none;" href="/media/exports/${encodeURIComponent(ex.filename)}" download>⬇ Download MP4</a>
        <button class="btn danger ghost small" onclick="deleteExport('${ex.id}')">✕</button>
      </div>
    </div>
  `).join("");
}

window.deleteExport = async function (id) {
  if (!confirm("Delete this exported video?")) return;
  await api(`/api/exports/${id}`, { method: "DELETE" });
  state.exports = state.exports.filter((x) => x.id !== id);
  renderExports();
  updateStats();
};

$("#renderBtn").addEventListener("click", async () => {
  if (!state.timelineClips.length) {
    return setStatus("#renderStatus", "Timeline khali hai! Pehle kam se kam 1 clip add karo.", "error");
  }
  const btn = $("#renderBtn");
  btn.disabled = true;
  setStatus("#renderStatus", "Rendering final MP4 with FFmpeg...");
  try {
    const payload = {
      title: $("#exportTitle").value.trim() || "viral_short",
      aspect: $("#exportAspect").value,
      master_original_volume: state.masterVol,
      auto_duck: state.autoDuck,
      duck_level: state.duckLevel,
      clips: state.timelineClips.map((c) => ({
        video_id: c.video_id, start: c.start, end: c.end,
        speed: c.speed, orig_volume: c.orig_volume, flip_h: c.flip_h, label: c.label,
      })),
      sfx_events: state.sfxEvents.map((e) => ({ sfx_id: e.sfx_id, at_sec: e.at_sec, volume: e.volume })),
      voiceover_events: state.voEvents.map((e) => ({ voiceover_id: e.voiceover_id, at_sec: e.at_sec, volume: e.volume })),
      text_overlays: state.textOverlays.map((t) => ({
        text: t.text, start_sec: t.start_sec, end_sec: t.end_sec,
        position: t.position, color: t.color, bg_style: t.bg_style, font_size: t.font_size,
      })),
    };
    const ex = await api("/api/render", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.exports.unshift(ex);
    renderExports();
    updateStats();
    $("#latestExportBox").innerHTML = `
      <video src="/media/exports/${encodeURIComponent(ex.filename)}" controls autoplay></video>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <div>
          <strong>${escapeHtml(ex.title)}</strong>
          <div class="muted">${ex.width}×${ex.height} · ${fmtSec(ex.duration)} · ${ex.size_mb} MB</div>
        </div>
        <a class="btn primary" style="text-decoration:none;" href="/media/exports/${encodeURIComponent(ex.filename)}" download>⬇ Download MP4</a>
      </div>
    `;
    setStatus("#renderStatus", `Done! ${ex.filename} (${ex.size_mb} MB)`, "ok");
    toast("Final MP4 ready!");
  } catch (err) {
    setStatus("#renderStatus", err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

// --- Global Keyboard Shortcuts ---
document.addEventListener("keydown", (e) => {
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
  if (!$("#tab-studio").classList.contains("active")) return;
  const k = e.key.toLowerCase();
  if (e.code === "Space") {
    e.preventDefault();
    if (state.playerMode === "preview") state.tlPlaying ? stopTimelinePlayback() : startTimelinePlayback();
    else $("#srcPlayBtn").click();
  } else if (k === "i") $("#setInBtn").click();
  else if (k === "o") $("#setOutBtn").click();
  else if (k === "s") $("#tlSplitBtn").click();
  else if (k === "m") {
    if (state.masterVol > 0) { state.lastNonZeroVol = state.masterVol; state.masterVol = 0; }
    else { state.masterVol = state.lastNonZeroVol || 0.2; }
    renderAudioBar();
    renderTimeline();
    saveDraft();
    toast(state.masterVol === 0 ? "Original audio MUTED" : `Original audio ${Math.round(state.masterVol * 100)}%`);
  } else if (e.key === "ArrowLeft") {
    e.preventDefault();
    setPlayhead(state.playhead - 0.5, true);
  } else if (e.key === "ArrowRight") {
    e.preventDefault();
    setPlayhead(state.playhead + 0.5, true);
  }
});

// --- Navigation Wiring ---
$$(".tab-btn").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
$$(".subtab-btn").forEach((b) => b.addEventListener("click", () => switchSubtab(b.dataset.subtab)));
$$("[data-jump]").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.jump)));
$("#openExportBtn").addEventListener("click", () => switchTab("exports"));
$("#modeSourceBtn").addEventListener("click", () => setPlayerMode("source"));
$("#modePreviewBtn").addEventListener("click", () => setPlayerMode("preview"));
$("#refreshExportsBtn").addEventListener("click", loadAll);
window.addEventListener("resize", () => updatePlayheadUI());

// Init
loadDraft();
loadAll().catch((err) => toast("Backend error: " + err.message));
