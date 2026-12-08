"use strict";

/* ============ utilitaires ============ */
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (x) => `${Math.round(Math.max(0, Math.min(1, x || 0)) * 100)}%`;

async function api(path, { method = "GET", body } = {}) {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { const d = await res.json(); detail = typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail); } catch { /* corps non JSON */ }
    throw new Error(detail || `Erreur ${res.status}`);
  }
  return res.json();
}

function toast(msg, kind = "") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = msg;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), kind === "err" ? 5000 : 2600);
}

async function busy(btn, fn) {
  btn.disabled = true;
  try { return await fn(); } catch (e) { toast(e.message, "err"); } finally { btn.disabled = false; }
}

const prefs = (() => {
  const KEY = "musicbot.prefs";
  let data = {};
  try { data = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch { data = {}; }
  return {
    get: (k, d) => (k in data ? data[k] : d),
    set: (k, v) => { data[k] = v; try { localStorage.setItem(KEY, JSON.stringify(data)); } catch { /* navigation privée */ } },
  };
})();

/* ============ état ============ */
const state = {
  styles: [], bands: {}, edges: [0.3, 0.52, 0.75],
  status: null,
  ambMode: prefs.get("ambMode", "reactive"),
  style: prefs.get("style", "fantasy"),
  strategy: prefs.get("strategy", "mirror"),
  hold: prefs.get("hold", 10),
  duck: prefs.get("duck", true),
  energy: prefs.get("energy", 0.45),
  presets: [], creation: null, creations: [],
};
const SCENES = { silence: "🤫 Silence", calme: "🍃 Calme", conversation: "💬 Conversation", anime: "🙌 Animé", fete: "🎉 Fête" };
const BAND_LABELS = { ambient: "Ambiance", gentle: "Doux", active: "Actif", intense: "Intense" };
const STINGERS = [["victory", "🏆", "Victoire"], ["defeat", "💀", "Défaite"], ["danger", "⚠️", "Danger"], ["discovery", "✨", "Découverte"], ["impact", "💥", "Impact"]];
const SUGGESTIONS = [
  "bar jazz enfumé sous la pluie", "combat de boss épique orchestral", "ville cyberpunk la nuit, néons",
  "lo-fi calme pour travailler", "taverne médiévale joyeuse", "course-poursuite électro rapide",
  "exploration mystérieuse dans une forêt elfique", "rock énergique pour une scène d'action",
];
const bandFor = (e) => (e < state.edges[0] ? "ambient" : e < state.edges[1] ? "gentle" : e < state.edges[2] ? "active" : "intense");
const styleOf = (key) => state.styles.find((s) => s.key === key);

function applyTheme(styleKey) {
  const s = styleOf(styleKey);
  if (!s) return;
  document.documentElement.style.setProperty("--c1", s.colors[0]);
  document.documentElement.style.setProperty("--c2", s.colors[1]);
}

/* ============ onglets ============ */
function showTab(tab) {
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${tab}`));
  $$("#tabbar button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  prefs.set("tab", tab);
  window.scrollTo({ top: 0 });
  if (tab === "biblio") loadPresets();
  if (tab === "reglages") loadSettings();
  if (tab === "creer") loadCreations();
}

/* ============ lecture locale (iPhone) ============ */
const local = {
  ctx: null, source: null, title: "",
  async play(url, title) {
    // Le contexte audio doit être créé/relancé pendant le geste utilisateur (règle iOS).
    this.ctx = this.ctx || new (window.AudioContext || window.webkitAudioContext)();
    await this.ctx.resume();
    $("#local-bar").classList.remove("hidden");
    $("#local-title").textContent = `Chargement… ${title}`;
    const buf = await fetch(url).then((r) => { if (!r.ok) throw new Error("fichier indisponible"); return r.arrayBuffer(); });
    const audio = await this.ctx.decodeAudioData(buf);
    this.stop(false);
    const src = this.ctx.createBufferSource();
    src.buffer = audio;
    src.loop = true;   // WAV décodé : boucle exacte, sans silence d'encodeur
    src.connect(this.ctx.destination);
    src.start();
    this.source = src;
    this.title = title;
    $("#local-title").textContent = `📱 ${title}`;
  },
  stop(hide = true) {
    if (this.source) { try { this.source.stop(); } catch { /* déjà arrêté */ } this.source = null; }
    if (hide) $("#local-bar").classList.add("hidden");
  },
};

async function playLocal(renderBody, title, btn) {
  const run = async () => {
    // Débloque l'audio iOS pendant le tap, avant l'attente réseau.
    local.ctx = local.ctx || new (window.AudioContext || window.webkitAudioContext)();
    local.ctx.resume();
    toast("Rendu de la boucle…");
    const r = await api("/render", { method: "POST", body: { ...renderBody, format: "wav" } });
    await local.play(r.url, title || r.title);
  };
  return btn ? busy(btn, run) : run().catch((e) => toast(e.message, "err"));
}

/* ============ ambiance : styles, réactif, manuel ============ */
function renderStyles() {
  const box = $("#styles");
  box.innerHTML = state.styles.map((s) => `
    <button class="style-card ${s.key === state.style ? "active" : ""}" data-style="${s.key}"
      style="--s1:${s.colors[0]};--s2:${s.colors[1]}">
      <div class="emoji">${s.emoji}</div>
      <div class="name">${esc(s.label)}</div>
      <div class="desc">${esc(s.description)}</div>
    </button>`).join("");
  const sel = styleOf(state.style);
  $("#style-desc").textContent = sel ? `${sel.emoji} ${sel.label} — ${sel.description}` : "";
  applyTheme(state.style);
  updateManualLabel();
}

async function selectStyle(key) {
  state.style = key;
  state.styleChangedAt = Date.now();   // évite qu'un statut encore en route ne ré-affiche l'ancien style
  prefs.set("style", key);
  renderStyles();
  const st = state.status;
  try {
    if (st?.reactive?.running) {
      await api("/reactive/config", { method: "POST", body: { style: key } });
      toast(`${styleOf(key).emoji} ${styleOf(key).label} : fondu en cours`);
    } else if (st?.mode === "manual") {
      await api("/manual/play", { method: "POST", body: { style: key, energy: state.energy } });
    }
  } catch (e) { toast(e.message, "err"); }
}

function setAmbMode(mode) {
  state.ambMode = mode;
  prefs.set("ambMode", mode);
  $$("#amb-mode button").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
  $("#panel-reactive").classList.toggle("hidden", mode !== "reactive");
  $("#panel-manual").classList.toggle("hidden", mode !== "manual");
  $("#style-hint").textContent = mode === "reactive" ? "la pièce règle l'intensité" : "tu règles l'intensité";
}

function setStrategy(v) {
  state.strategy = v;
  prefs.set("strategy", v);
  $$("#strategy button").forEach((b) => b.classList.toggle("active", b.dataset.v === v));
  $("#strategy-help").textContent = v === "mirror"
    ? "La musique suit la pièce : calme quand c'est calme, énergique quand ça s'anime."
    : "La musique équilibre la pièce : elle remplit le silence et s'apaise quand c'est bruyant.";
  if (state.status?.reactive?.running) api("/reactive/config", { method: "POST", body: { strategy: v } }).catch((e) => toast(e.message, "err"));
}

async function toggleReactive() {
  const running = state.status?.reactive?.running;
  await busy($("#btn-reactive"), async () => {
    if (running) {
      await api("/reactive/stop", { method: "POST" });
      toast("Écoute arrêtée");
    } else {
      await api("/reactive/start", { method: "POST", body: { style: state.style, strategy: state.strategy, hold_s: state.hold, voice_ducking: state.duck } });
      toast("🎙️ Le micro écoute la pièce", "ok");
    }
  });
}

function updateManualLabel() {
  const s = styleOf(state.style);
  const band = bandFor(state.energy);
  $("#energy-val").textContent = `${Math.round(state.energy * 100)} %`;
  $("#manual-band").textContent = BAND_LABELS[band];
  const pal = s?.bands.find((b) => b.band === band);
  $("#manual-title").textContent = pal ? `${s.emoji} ${pal.title} · ${Math.round(pal.tempo)} BPM` : "—";
}

let manualTimer = null;
function onEnergyInput() {
  state.energy = parseFloat($("#energy").value);
  prefs.set("energy", state.energy);
  updateManualLabel();
  if (state.status?.mode === "manual") {   // déjà en lecture : suit le curseur (limité à 1 requête / 400 ms)
    clearTimeout(manualTimer);
    manualTimer = setTimeout(() => api("/manual/play", { method: "POST", body: { style: state.style, energy: state.energy } }).catch((e) => toast(e.message, "err")), 400);
  }
}

/* ============ statut temps réel ============ */
function renderStatus(st) {
  state.status = st;
  const player = st.player || {};
  const playing = Boolean(player.playing);
  $("#nowbar").classList.toggle("playing", playing);
  const rawTitle = player.playing || "";
  const title = rawTitle.includes(":") ? rawTitle.split(":").slice(1).join(":") : rawTitle;
  let sub = "Choisis une ambiance";
  const src = st.source || {};
  const sty = styleOf(src.style);
  if (st.mode === "reactive") sub = `🎙️ ${sty ? `${sty.emoji} ${sty.label}` : ""} · ${BAND_LABELS[st.reactive?.decision?.band] || "…"}`;
  else if (st.mode === "manual") sub = `🎚️ ${sty ? `${sty.emoji} ${sty.label}` : ""} · ${BAND_LABELS[src.band] || ""}`;
  else if (st.mode === "preset") sub = `📚 ${src.name || ""}${src.variation ? ` · v${src.variation}` : ""}`;
  else if (st.mode === "creation") sub = "✨ Création";
  if (playing && player.tempo) sub += ` · ${Math.round(player.tempo)} BPM`;
  if (!playing && player.fading?.length) sub = "Fondu de sortie…";
  $("#now-title").textContent = playing ? title : (st.audio === false ? "Serveur sans audio" : "Prêt");
  $("#now-sub").textContent = sub;
  if (document.activeElement !== $("#volume")) {
    $("#volume").value = st.volume;
    $("#volume-val").textContent = `${Math.round((st.volume / 0.9) * 100)} %`;
  }

  // Réactif
  const r = st.reactive || {};
  const btn = $("#btn-reactive");
  btn.querySelector("span").textContent = r.running ? "Arrêter l'écoute" : "Écouter la pièce";
  btn.classList.toggle("danger", Boolean(r.running));
  btn.classList.toggle("primary", !r.running);
  $("#dash").classList.toggle("hidden", !r.running);
  if (r.running && r.ambience) {
    const a = r.ambience, d = r.decision || {};
    $("#scene").textContent = SCENES[a.scene] || a.scene;
    $("#uptime").textContent = `${Math.floor((r.uptime_s || 0) / 60)} min ${Math.round((r.uptime_s || 0) % 60)} s`;
    $$("#ladder .step").forEach((s) => s.classList.toggle("on", s.dataset.band === d.band));
    $("#marker").style.left = `${Math.max(3, Math.min(97, (d.energy || 0) * 100))}%`;
    for (const [id, v] of [["activity", a.activity], ["voice", a.voice], ["music", a.music_share]]) {
      $(`#m-${id}`).style.width = pct(v);
      $(`#v-${id}`).textContent = pct(v);
    }
    // Valeurs réellement jouées (pendant un fondu, la cible du mapper peut différer).
    const tempo = player.tempo || d.tempo;
    const key = player.key ? player.key.split(" ") : [d.key, d.mode];
    $("#s-tempo").textContent = tempo ? Math.round(tempo) : "—";
    $("#s-key").textContent = key[0] ? `${key[0]} ${(key[1] || "").slice(0, 3)}` : "—";
    $("#s-duck").textContent = d.duck_db ? `${d.duck_db} dB` : "0 dB";
    $("#calib-warn").classList.toggle("hidden", r.calibrated !== false);
  }
  const errBox = $("#reactive-err");
  errBox.classList.toggle("hidden", !r.error);
  errBox.textContent = r.error || "";
  if (r.running && r.style && r.style !== state.style && Date.now() - (state.styleChangedAt || 0) > 4000) {
    state.style = r.style;
    renderStyles();
  }

  // Calibration
  const cal = st.calibration || {};
  if (cal.state) {
    $("#btn-calibrate").disabled = cal.state === "running";
    $("#btn-calibrate").textContent = cal.state === "running" ? "Calibration en cours…" : "Relancer la calibration";
    const log = $("#calib-log");
    log.classList.toggle("hidden", !(cal.log && cal.log.length));
    log.textContent = (cal.log || []).join("\n") + (cal.error ? `\n❌ ${cal.error}` : "");
    if (cal.state === "done" && !state.calibDone) { state.calibDone = true; loadSettings(); toast("Calibration terminée", "ok"); }
  }
}

// Temps réel : WebSocket si le serveur le permet, sinon interrogation toutes les secondes (même rendu).
const link = { wsFailures: 0, polling: false };

function connect() {
  if (link.wsFailures >= 2) { startPolling(); return; }
  const proto = location.protocol === "https:" ? "wss" : "ws";
  let ws, opened = false;
  try { ws = new WebSocket(`${proto}://${location.host}/api/ws`); } catch { link.wsFailures++; setTimeout(connect, 500); return; }
  ws.onopen = () => { opened = true; link.wsFailures = 0; link.polling = false; $("#conn-dot").className = "dot on"; };
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "status") renderStatus(msg);
  };
  ws.onclose = () => {
    if (!opened) link.wsFailures++;
    $("#conn-dot").className = "dot off";
    setTimeout(connect, opened ? 2000 : 300);
  };
  ws.onerror = () => ws.close();
}

function startPolling() {
  if (link.polling) return;
  link.polling = true;
  // Réessaie le WebSocket de temps en temps (ex. PC redémarré pendant que l'app était ouverte).
  const retry = () => { if (!link.polling) return; link.wsFailures = 1; connect(); setTimeout(retry, 30000); };
  setTimeout(retry, 30000);
  const tick = async () => {
    if (!link.polling) return;   // le WebSocket a repris la main
    if (document.visibilityState === "visible") {
      try {
        renderStatus(await api("/status"));
        $("#conn-dot").className = "dot on";
      } catch {
        $("#conn-dot").className = "dot off";
      }
    }
    setTimeout(tick, 1000);
  };
  tick();
}

/* ============ créer ============ */
function renderSuggestions() {
  $("#suggestions").innerHTML = SUGGESTIONS.map((s) => `<button class="chip-btn">${esc(s)}</button>`).join("");
}

async function createMusic() {
  const prompt = $("#prompt").value.trim();
  if (prompt.length < 3) { toast("Décris l'ambiance voulue", "err"); return; }
  const btn = $("#btn-create");
  btn.disabled = true;
  $("#create-progress").classList.remove("hidden");
  $("#result").classList.add("hidden");
  const t0 = Date.now();
  const timer = setInterval(() => { $("#create-elapsed").textContent = `${Math.round((Date.now() - t0) / 1000)} s`; }, 500);
  try {
    const job = await api("/create", { method: "POST", body: { prompt } });
    let res = job;
    while (res.state === "running") {
      await new Promise((r) => setTimeout(r, 1000));
      res = await api(`/create/${job.id}`);
    }
    if (res.state === "error") throw new Error(res.error);
    state.creation = res.result;
    renderResult(res.result);
    loadCreations();
  } catch (e) {
    toast(e.message, "err");
  } finally {
    clearInterval(timer);
    btn.disabled = false;
    $("#create-progress").classList.add("hidden");
  }
}

function renderResult(c) {
  const p = c.params;
  const box = $("#result");
  box.classList.remove("hidden");
  const bars = (v) => `<div class="bar"><i style="width:${pct(v)}"></i></div>`;
  box.innerHTML = `
    <div class="result-head">
      <div class="badge">✨</div>
      <div style="min-width:0;flex:1">
        <h3 style="font-size:18px">${esc(p.title)}</h3>
        <p class="small muted">« ${esc(c.prompt)} »</p>
      </div>
    </div>
    <div class="tags">
      <span class="tag">${Math.round(p.tempo)} BPM</span><span class="tag">${esc(p.key)} ${esc(p.mode)}</span>
      <span class="tag">${esc(p.groove)}</span><span class="tag">${esc(p.progression)}</span>
      <span class="tag">${p.loop_bars} mesures</span>
      <span class="tag">${c.source === "llm" ? `🧠 ${esc(c.model)} · ${c.elapsed_s} s` : "mots-clés"}</span>
    </div>
    ${p.notes ? `<p class="small muted">${esc(p.notes)}</p>` : ""}
    <div class="meters">
      <div class="meter"><span>Énergie</span>${bars(p.energy)}<span class="val">${pct(p.energy)}</span></div>
      <div class="meter"><span>Tension</span>${bars(p.tension)}<span class="val">${pct(p.tension)}</span></div>
      <div class="meter"><span>Brillance</span>${bars(p.brightness)}<span class="val">${pct(p.brightness)}</span></div>
    </div>
    <div class="tracks">${p.tracks.map((t) => `
      <div class="track"><span class="role">${esc(t.role)}</span><span>${esc(t.instrument.replaceAll("_", " "))}</span><div class="bar"><i style="width:${pct(t.volume)}"></i></div></div>`).join("")}
    </div>
    <div class="actions">
      <button class="btn primary" data-act="pc"><svg width="18" height="18"><use href="#i-speaker"/></svg>Enceinte</button>
      <button class="btn" data-act="local"><svg width="18" height="18"><use href="#i-phone"/></svg>iPhone</button>
      <button class="btn" data-act="save">💾 Enregistrer</button>
      <button class="btn" data-act="download">⬇️ Télécharger</button>
    </div>`;
  box.onclick = (ev) => {
    const b = ev.target.closest("[data-act]");
    if (!b) return;
    const act = b.dataset.act;
    if (act === "pc") busy(b, async () => { await api("/live/play", { method: "POST", body: { creation: c.id, transition: "crossfade", bars: 2 } }); toast("▶︎ Sur l'enceinte", "ok"); });
    if (act === "local") playLocal({ creation: c.id }, p.title, b);
    if (act === "save") savePreset({ creation: c.id }, p.title);
    if (act === "download") downloadSheet({ creation: c.id }, p.title);
  };
}

async function loadCreations() {
  try {
    state.creations = await api("/creations");
  } catch { return; }
  const box = $("#creations");
  if (!state.creations.length) { box.innerHTML = `<p class="small faint">Aucune création pour l'instant.</p>`; return; }
  box.innerHTML = state.creations.map((c) => `
    <div class="item" data-id="${c.id}">
      <div class="meta"><b>${esc(c.params.title)}</b><span>${esc(c.prompt)}</span></div>
      <button class="icon-btn" data-act="open" aria-label="Ouvrir"><svg><use href="#i-more"/></svg></button>
    </div>`).join("");
  box.onclick = (ev) => {
    const item = ev.target.closest(".item");
    if (!item) return;
    const c = state.creations.find((x) => x.id === item.dataset.id);
    if (c) { state.creation = c; renderResult(c); $("#result").scrollIntoView({ behavior: "smooth", block: "start" }); }
  };
}

/* ============ feuilles d'actions ============ */
function sheet(title, buttons) {
  const back = document.createElement("div");
  back.className = "sheet-backdrop";
  back.innerHTML = `<div class="sheet"><div class="grab"></div><h3>${esc(title)}</h3><div class="list"></div></div>`;
  const list = back.querySelector(".list");
  for (const [label, fn, cls] of buttons) {
    const b = document.createElement("button");
    b.className = `btn block ${cls || ""}`;
    b.textContent = label;
    b.onclick = async () => { back.remove(); await fn(); };
    list.append(b);
  }
  const cancel = document.createElement("button");
  cancel.className = "btn block";
  cancel.textContent = "Annuler";
  cancel.onclick = () => back.remove();
  list.append(cancel);
  back.onclick = (ev) => { if (ev.target === back) back.remove(); };
  document.body.append(back);
}

function downloadSheet(renderBody, title) {
  const go = (fmt) => async () => {
    try {
      toast("Rendu en cours…");
      const r = await api("/render", { method: "POST", body: { ...renderBody, format: fmt } });
      const blob = await fetch(r.url).then((res) => res.blob());
      const file = new File([blob], r.file, { type: blob.type || "audio/wav" });
      // iOS (app installée) : pas de téléchargement direct -> feuille de partage « Enregistrer dans Fichiers ».
      // Le partage exige un nouveau geste utilisateur, d'où ce second bouton une fois le fichier prêt.
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        sheet(`${r.file} (${(blob.size / 1e6).toFixed(1)} Mo)`, [
          ["📤 Partager / Enregistrer dans Fichiers", () => navigator.share({ files: [file], title: r.title }).catch(() => {})],
        ]);
      } else {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = r.file;
        document.body.append(a);
        a.click();
        setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
      }
    } catch (e) { toast(e.message, "err"); }
  };
  sheet(`Télécharger « ${title} »`, [
    ["WAV · boucle parfaite (jeux, montage)", go("wav")],
    ["MP3 · léger, lisible partout", go("mp3")],
    ["OGG · points de boucle intégrés", go("ogg")],
  ]);
}

async function savePreset(body, title) {
  const suggested = (title || "preset").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 40);
  const name = prompt("Nom du preset (lettres, chiffres, _ ou -)", suggested);
  if (!name) return;
  try {
    await api("/presets", { method: "POST", body: { name, ...body } });
    toast(`💾 Preset « ${name} » enregistré`, "ok");
  } catch (e) { toast(e.message, "err"); }
}

/* ============ bibliothèque ============ */
function renderStingers() {
  $("#stingers").innerHTML = STINGERS.map(([k, e, l]) => `<button data-k="${k}"><span>${e}</span>${l}</button>`).join("");
  $("#stingers").onclick = (ev) => {
    const b = ev.target.closest("button");
    if (b) api("/live/stinger", { method: "POST", body: { kind: b.dataset.k } }).then(() => toast(`${b.textContent.trim()} !`)).catch((e) => toast(e.message, "err"));
  };
}

async function loadPresets() {
  try { state.presets = await api("/presets"); } catch (e) { toast(e.message, "err"); return; }
  renderPresets();
}

function renderPresets() {
  const q = $("#preset-search").value.trim().toLowerCase();
  const items = state.presets.filter((p) => !q || `${p.name} ${p.title} ${p.prompt} ${p.tags.join(" ")}`.toLowerCase().includes(q));
  $("#preset-count").textContent = `${items.length} / ${state.presets.length}`;
  $("#presets").innerHTML = items.map((p) => `
    <div class="item" data-name="${esc(p.name)}">
      <div class="meta">
        <b>${esc(p.title || p.name)}</b>
        <span>${Math.round(p.tempo)} BPM · ${esc(p.key)} ${esc(p.mode)} · ${esc(p.groove)}</span>
        ${p.variations.length ? `<div class="vars">${p.variations.map((v) => `<button class="pill" data-var="${v}">v${v}</button>`).join("")}</div>` : ""}
      </div>
      <button class="icon-btn" data-act="play" aria-label="Jouer sur l'enceinte"><svg><use href="#i-play"/></svg></button>
      <button class="icon-btn" data-act="more" aria-label="Plus d'actions"><svg><use href="#i-more"/></svg></button>
    </div>`).join("") || `<p class="small faint">Aucun preset.</p>`;
}

function onPresetClick(ev) {
  const item = ev.target.closest(".item");
  if (!item) return;
  const name = item.dataset.name;
  const p = state.presets.find((x) => x.name === name);
  const varBtn = ev.target.closest("[data-var]");
  const act = ev.target.closest("[data-act]")?.dataset.act;
  const play = (variation) => api("/live/play", { method: "POST", body: { preset: name, variation, transition: "auto", bars: 2 } })
    .then(() => toast(`▶︎ ${p.title || name}${variation ? ` v${variation}` : ""}`, "ok")).catch((e) => toast(e.message, "err"));
  if (varBtn) { play(parseInt(varBtn.dataset.var, 10)); return; }
  if (act === "play") { play(null); return; }
  if (act === "more") {
    sheet(p.title || name, [
      ["📱 Écouter sur l'iPhone", () => playLocal({ preset: name }, p.title || name)],
      ["🎲 Créer 3 variations", async () => { try { await api(`/presets/${encodeURIComponent(name)}/variations`, { method: "POST", body: { count: 3, strength: 0.6 } }); toast("Variations créées", "ok"); loadPresets(); } catch (e) { toast(e.message, "err"); } }],
      ["⬇️ Télécharger", () => downloadSheet({ preset: name }, p.title || name)],
      ["🗑️ Supprimer", async () => { if (!confirm(`Supprimer définitivement « ${name} » ?`)) return; try { await api(`/presets/${encodeURIComponent(name)}`, { method: "DELETE" }); toast("Supprimé"); loadPresets(); } catch (e) { toast(e.message, "err"); } }, "danger"],
    ]);
  }
}

/* ============ réglages ============ */
async function loadSettings() {
  // Chaque bloc s'affiche dès que sa réponse arrive (la vérification d'Ollama peut prendre un instant).
  const fail = (e) => toast(e.message, "err");
  api("/devices").then((dev) => {
    const fill = (sel, names, current) => {
      const cur = String(current ?? "");
      const match = names.find((n) => cur && n.toLowerCase().includes(cur.toLowerCase()));
      $(sel).innerHTML = `<option value="">Par défaut (Windows)</option>` + names.map((n) => `<option ${n === match ? "selected" : ""}>${esc(n)}</option>`).join("");
    };
    fill("#dev-out", dev.outputs, dev.output);
    fill("#dev-in", dev.inputs, dev.input);
  }).catch(fail);
  api("/calibration").then((cal) => {
    const c = cal.calibration || {};
    $("#calib-info").innerHTML = c.date ? `
      <dt>Date</dt><dd>${esc(c.date)}</dd>
      <dt>Retard enceinte → micro</dt><dd>${Math.round((c.delay_s + (c.output_latency_s || 0)) * 1000)} ms</dd>
      <dt>Qualité de mesure</dt><dd>${c.correlation >= 0.6 ? "✅" : "⚠️"} ${c.correlation}</dd>
      <dt>Bruit de fond</dt><dd>${c.floor_db} dB</dd>` : `<dt>État</dt><dd>⚠️ jamais calibré</dd>`;
  }).catch(fail);
  $("#health").innerHTML = `<dt>Vérification…</dt><dd></dd>`;
  api("/health").then((health) => {
    $("#health").innerHTML = `
      <dt>Modèle de langage</dt><dd>${esc(health.model)} ${health.ollama ? "✅" : "❌"}</dd>
      <dt>Soundfont (FluidSynth)</dt><dd>${health.fluidsynth === true ? "✅" : `⚠️ ${esc(health.fluidsynth)}`}</dd>
      <dt>Audio du PC</dt><dd>${health.audio ? "✅" : "désactivé"}</dd>
      <dt>Version</dt><dd>${esc(health.version)}</dd>`;
  }).catch(fail);
}

/* ============ démarrage ============ */
async function init() {
  $$("#tabbar button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  document.addEventListener("click", (ev) => { const g = ev.target.closest("[data-goto]"); if (g) { ev.preventDefault(); showTab(g.dataset.goto); } });
  $$("#amb-mode button").forEach((b) => b.addEventListener("click", () => setAmbMode(b.dataset.mode)));
  $$("#strategy button").forEach((b) => b.addEventListener("click", () => setStrategy(b.dataset.v)));
  $("#styles").addEventListener("click", (ev) => { const c = ev.target.closest("[data-style]"); if (c) selectStyle(c.dataset.style); });
  $("#btn-reactive").addEventListener("click", toggleReactive);
  $("#hold").value = state.hold;
  $("#hold-val").textContent = `${state.hold} s`;
  $("#hold").addEventListener("input", () => { state.hold = parseInt($("#hold").value, 10); $("#hold-val").textContent = `${state.hold} s`; prefs.set("hold", state.hold); });
  $("#hold").addEventListener("change", () => { if (state.status?.reactive?.running) api("/reactive/config", { method: "POST", body: { hold_s: state.hold } }).catch((e) => toast(e.message, "err")); });
  $("#duck").checked = state.duck;
  $("#duck").addEventListener("change", () => { state.duck = $("#duck").checked; prefs.set("duck", state.duck); if (state.status?.reactive?.running) api("/reactive/config", { method: "POST", body: { voice_ducking: state.duck } }).catch((e) => toast(e.message, "err")); });
  $("#energy").value = state.energy;
  $("#energy").addEventListener("input", onEnergyInput);
  $("#btn-manual").addEventListener("click", (ev) => busy(ev.currentTarget, async () => { await api("/manual/play", { method: "POST", body: { style: state.style, energy: state.energy } }); toast("▶︎ Sur l'enceinte", "ok"); }));
  $("#btn-manual-local").addEventListener("click", (ev) => { const s = styleOf(state.style); playLocal({ style: state.style, energy: state.energy }, `${s.emoji} ${s.label} · ${BAND_LABELS[bandFor(state.energy)]}`, ev.currentTarget); });
  $("#btn-stop").addEventListener("click", () => api("/live/stop?bars=2", { method: "POST" }).then(() => toast("Fondu de sortie")).catch((e) => toast(e.message, "err")));
  $("#btn-volume").addEventListener("click", () => $("#volume-row").classList.toggle("hidden"));
  let volTimer = null;
  $("#volume").addEventListener("input", () => {
    const v = parseFloat($("#volume").value);
    $("#volume-val").textContent = `${Math.round((v / 0.9) * 100)} %`;
    clearTimeout(volTimer);
    volTimer = setTimeout(() => api("/live/volume", { method: "POST", body: { volume: v } }).catch((e) => toast(e.message, "err")), 150);
  });
  $("#local-stop").addEventListener("click", () => local.stop());
  $("#btn-create").addEventListener("click", createMusic);
  $("#suggestions").addEventListener("click", (ev) => { const b = ev.target.closest(".chip-btn"); if (b) { $("#prompt").value = b.textContent; $("#prompt").focus(); } });
  $("#preset-search").addEventListener("input", renderPresets);
  $("#presets").addEventListener("click", onPresetClick);
  $("#btn-devices").addEventListener("click", (ev) => busy(ev.currentTarget, async () => { await api("/devices", { method: "POST", body: { input: $("#dev-in").value, output: $("#dev-out").value } }); toast("Périphériques enregistrés", "ok"); }));
  $("#btn-calibrate").addEventListener("click", (ev) => busy(ev.currentTarget, async () => {
    if (!confirm("La calibration arrête la musique et joue du bruit sur l'enceinte pendant ~12 s. Silence dans la pièce. Continuer ?")) return;
    state.calibDone = false;
    await api("/calibrate", { method: "POST" });
  }));

  setAmbMode(state.ambMode);
  setStrategy(state.strategy);
  renderSuggestions();
  renderStingers();
  try {
    const data = await api("/styles");
    state.styles = data.styles;
    state.edges = data.edges;
    if (!styleOf(state.style)) state.style = state.styles[0].key;
    renderStyles();
  } catch (e) { toast(`Serveur injoignable : ${e.message}`, "err"); }
  connect();
  showTab(prefs.get("tab", "ambiance"));

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => { /* HTTP local : pas de SW */ });
}

document.addEventListener("DOMContentLoaded", init);
