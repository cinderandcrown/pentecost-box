// Pentecost Box pastor console. Plain JavaScript, served by the box, works with no internet.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  let token = sessionStorageGet("pbox.t"), LANGS = [], status = null, ws = null;

  function sessionStorageGet(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } }
  function sessionStorageSet(k, v) { try { v ? sessionStorage.setItem(k, v) : sessionStorage.removeItem(k); } catch (e) {} }
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  async function api(path, opts = {}) {
    const r = await fetch(path, { ...opts, headers: { "content-type": "application/json", ...(token ? { authorization: "Bearer " + token } : {}), ...(opts.headers || {}) },
      body: opts.body && typeof opts.body !== "string" ? JSON.stringify(opts.body) : opts.body });
    if (r.status === 401 && !path.startsWith("/api/auth")) { showGate(); throw new Error("Sign in again"); }
    const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
    if (!r.ok) throw new Error(data.detail || data || r.statusText);
    return data;
  }
  const langName = (c) => (LANGS.find((l) => l.code === c) || { name: c }).name;

  // ---------------------------------------------------------------- sign in
  async function boot() {
    const st = await api("/api/auth/state");
    if (st.signed_in && token) return enter();
    showGate(!st.initialized);
  }
  let firstRun = false;
  function showGate(first) {
    if (first !== undefined) firstRun = first;
    $("shell").classList.add("hidden"); $("gate").classList.remove("hidden");
    $("gate-msg").textContent = firstRun ? "Welcome. Choose an admin PIN (at least 6 digits; 8+ in the field)." : "Enter your admin PIN";
    $("pin2").classList.toggle("hidden", !firstRun); $("gate-go").textContent = firstRun ? "Set PIN" : "Sign in";
    $("pin").focus();
  }
  $("gate-go").onclick = async () => {
    $("gate-err").textContent = "";
    try {
      if (firstRun && $("pin").value !== $("pin2").value) throw new Error("The two PINs don't match");
      const r = await api(firstRun ? "/api/auth/setup" : "/api/auth/login", { method: "POST", body: { pin: $("pin").value } });
      token = r.token; sessionStorageSet("pbox.t", token); $("pin").value = $("pin2").value = ""; enter();
    } catch (e) { $("gate-err").textContent = e.message; }
  };
  $("pin").onkeydown = $("pin2").onkeydown = (e) => { if (e.key === "Enter") $("gate-go").click(); };
  $("logout").onclick = async () => { try { await api("/api/auth/logout", { method: "POST" }); } catch (e) {} token = null; sessionStorageSet("pbox.t", null); showGate(false); };

  async function enter() {
    $("gate").classList.add("hidden"); $("shell").classList.remove("hidden");
    const l = await api("/api/languages"); LANGS = l.all;
    if (window.innerWidth < 1100) { $("forge").classList.add("min"); forgeBtn(); }
    fillLangSelects(); connectFeed(); refresh(); loadSetup(); renderLanguages(l); loadShare(); forgeTips();
    setInterval(refresh, 4000);
  }

  // ---------------------------------------------------------------- navigation
  document.querySelectorAll(".nav [data-view]").forEach((b) => (b.onclick = () => {
    document.querySelectorAll(".nav [data-view]").forEach((x) => x.classList.toggle("on", x === b));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("hidden", v.id !== "v-" + b.dataset.view));
    ({ setup: loadSetup, sessions: loadSessions, share: loadShare, languages: async () => renderLanguages(await api("/api/languages")),
       system: loadSystem, whisper: loadWhisper })[b.dataset.view]?.();
  }));

  // ---------------------------------------------------------------- live
  const CAPS = {};             // latest caption per language (memory only)
  let srcChoice = null;        // null = not touched yet, follow the box
  const srcValue = () => (document.querySelector('input[name="src"]:checked') || {}).value || "";
  document.querySelectorAll('input[name="src"]').forEach((r) => (r.onchange = () => { srcChoice = r.value; paintSource(); }));
  $("btn-start").onclick = async () => {
    const b = $("btn-start"); b.disabled = true;
    try { const src = srcValue(); await api("/api/session/start", { method: "POST", body: src ? { source: src } : {} });
      if (src === "pulpit" && !(status && status.pulpit && status.pulpit.active)) forgeSay("Live on the pulpit phone input. Open /pulpit on the pulpit phone and press Start there.");
      refresh(); } catch (e) { forgeSay(e.message); } finally { b.disabled = false; } };
  $("btn-stop").onclick = async () => { if (!confirm("Stop translation for everyone?")) return; await api("/api/session/stop", { method: "POST" }); refresh(); };
  $("notice-send").onclick = async () => { await api("/api/notice", { method: "POST", body: { text: $("notice-text").value } }); $("notice-text").value = ""; };
  $("pin-show").onchange = (e) => { $("pin").type = $("pin2").type = e.target.checked ? "text" : "password"; };

  const STAGE = { speech: "Speech (Whisper)", translator: "Translation", "translator-fast": "Fast translation", assistant: "Assistant", voice: "Voice (TTS)" };
  const fmtS = (x) => (x ? x.toFixed(1) + " s" : "—");
  const fmtUp = (s) => { if (!s) return "—"; const m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} m` : `${m} m ${Math.floor(s % 60)} s`; };
  function srcLabel(spec) {
    if (!spec || spec === "default") return "PC microphone (default input)";
    if (spec === "pulpit") return "Pulpit phone";
    if (/^(file|file-fast|ffmpeg):/.test(spec)) return "File · " + spec.replace(/^[a-z-]+:/, "").split(/[\\/]/).pop();
    if (spec === "silence") return "Silence (test)";
    return "Input device " + spec;
  }
  function paintSource() {
    if (!status) return;
    const live = status.live, cur = status.source || "";
    const cfg = status.configured_source ?? cur;
    $("src-cfg").textContent = srcLabel(cfg);
    if (srcChoice === null || live) {
      const v = live ? (cur === "pulpit" ? "pulpit" : cur === "default" && cfg !== "default" ? "default" : "") : "";
      const r = document.querySelector(`input[name="src"][value="${v}"]`); if (r) r.checked = true;
    }
    document.querySelectorAll('input[name="src"]').forEach((r) => (r.disabled = live));
    const pu = status.pulpit || {};
    $("src-pulpit").textContent = pu.sending ? (pu.muted ? "connected · muted" : "connected · sending") : pu.active ? "connected · idle" : "not connected";
    $("src-now").textContent = live ? "Listening to: " + srcLabel(cur) + (cur === "pulpit" && !pu.sending ? " (waiting for the phone)" : "") : "";
  }

  async function refresh() {
    try { status = await api("/api/status"); } catch (e) { return; }
    const live = status.live;
    $("live-state").textContent = live ? "Live" : status.conversation ? "Whisper mode" : "Stopped";
    $("live-state").classList.toggle("live", live);
    const total = Object.values(status.listeners || {}).reduce((a, c) => a + c.total, 0);
    $("live-sub").textContent = live ? `${total} listener${total === 1 ? "" : "s"} · ${status.url}` :
      status.servers_ready ? "Ready. Press Start when the service begins." : "Models are still loading…";
    $("btn-start").classList.toggle("hidden", live); $("btn-stop").classList.toggle("hidden", !live);
    const nm = status.network_mode || "field";
    $("net-badge").className = "pill net " + (nm === "field" ? "field good" : "connected warn");
    $("net-text").textContent = nm === "field" ? "Field mode · offline" : "Connected mode";
    $("net-badge").title = nm === "field" ? "Field mode: the box never connects to the internet" : "Connected mode: outbound relay allowed";
    const h = status.https || {};
    $("https-badge").className = "pill " + (h.enabled ? (h.lan ? "good" : "warn") : "");
    $("https-text").textContent = h.enabled ? (h.lan ? `HTTPS :${h.port}` : `HTTPS :${h.port} · this PC only`) : "HTTPS off";
    $("total-badge").className = "pill " + (live ? "live" : "");
    $("total-text").textContent = `${total} listening`;
    const ls = Object.values(status.engine?.langs || {});
    const worst = (k) => ls.reduce((a, v) => Math.max(a, v[k] || 0), 0);
    $("st-listeners").textContent = total; $("st-p50").textContent = live ? fmtS(worst("p50")) : "—";
    $("st-p95").textContent = live ? fmtS(worst("p95")) : "—"; $("st-uptime").textContent = live ? fmtUp(status.engine.uptime_s) : "—";
    $("health").innerHTML = Object.entries(status.stages || {}).map(([n, ok]) =>
      `<span class="pill ${ok ? "good" : "bad"}"><span class="dot"></span>${esc(STAGE[n] || n)} · ${ok ? "ready" : "down"}</span>`).join("") ||
      `<span class="muted small">No model servers reported yet.</span>`;
    if (!live) setLevel(null);
    paintSource();
    renderLangCards(status);
    renderChecklist(status.setup);
  }
  function setLevel(db) {
    if (db === null || db === undefined) { $("meter-bar").style.width = "0%"; $("level-db").textContent = "—"; return; }
    const pct = Math.max(0, Math.min(100, (db + 70) * (100 / 70)));
    $("meter-bar").style.width = pct + "%"; $("level-db").textContent = db <= -100 ? "silent" : db.toFixed(0) + " dB";
  }

  function renderLangCards(st) {
    const box = $("lang-cards"); const langs = st.engine?.langs || {};
    const codes = st.live ? Object.keys(langs) : st.enabled;
    box.innerHTML = codes.map((c) => {
      const v = langs[c] || {}; const n = (st.listeners[c] || {}).total || 0, a = (st.listeners[c] || {}).audio || 0;
      const p95 = v.p95 || 0, pct = Math.min(100, (p95 / 5) * 100), cls = p95 > 3 ? "bad" : p95 > 2.2 ? "warn" : "";
      const tags = [v.fallback ? "faster model" : "", v.tts ? "audio on" : "", v.paused ? "PAUSED" : "", v.glossary_misses ? `${v.glossary_misses} glossary misses` : ""].filter(Boolean);
      const l = LANGS.find((x) => x.code === c) || {};
      return `<div class="lc" data-lang="${esc(c)}"><div class="top"><b>${esc(langName(c))}</b><span class="muted small">${esc(l.native || "")}</span></div>
        <div class="nums"><span><strong>${n}</strong> reading</span><span><strong>${a}</strong> audio</span>${st.live ? `<span><strong>${(v.p50 || 0).toFixed(1)}</strong>/<strong>${p95.toFixed(1)}</strong> s</span>` : ""}</div>
        <div class="bar" title="delay, worst 5%"><i class="${cls}" style="width:${pct}%"></i></div>
        <div class="cap" dir="${l.rtl ? "rtl" : "auto"}" lang="${esc(c)}">${esc(CAPS[c] || "")}</div>
        ${tags.length ? `<div class="small">${tags.map((t) => `<span class="pill">${esc(t)}</span>`).join(" ")}</div>` : ""}</div>`;
    }).join("");
  }
  function setCaption(lang, text) {
    CAPS[lang] = text;
    const el = document.querySelector(`.lc[data-lang="${CSS.escape(lang)}"] .cap`); if (el) el.textContent = text;
  }

  function addFeed(id, html, max = 80) {
    const f = $(id); const d = document.createElement("div"); d.className = "item"; d.innerHTML = html;
    f.appendChild(d); while (f.children.length > max) f.removeChild(f.firstChild); f.scrollTop = f.scrollHeight;
  }

  function connectFeed() {
    if (ws) { ws.onclose = null; ws.close(); }
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws/console?token=${encodeURIComponent(token)}`);
    ws.onmessage = (e) => onEvent(JSON.parse(e.data));
    ws.onclose = () => setTimeout(connectFeed, 2000);
  }

  function onEvent(ev) {
    switch (ev.type) {
      case "audio.level": setLevel(ev.db); break;
      case "caption": if (ev.text) setCaption(ev.lang, ev.text); break;
      case "pulpit.connect": case "pulpit.disconnect": case "pulpit.mute": case "session.state": refresh(); break;
      case "sentence": addFeed("transcript", `${esc(ev.text)}${ev.conf < 0.5 ? ' <span class="warn">(unsure)</span>' : ""}`); break;
      case "scripture.card": addFeed("scripture-feed", `<b>${esc(ev.label)}</b> <span class="muted small">${esc(ev.kind || "")}</span>`, 30); break;
      case "agent.action": addFeed("actions", `<span class="${ev.level === "error" ? "bad" : ev.level === "warn" ? "warn" : "muted"}">${esc(ev.agent)}</span> · ${esc(ev.what)} <span class="muted">— ${esc(ev.why)}</span>`); break;
      case "forge.tip": showTip(ev); break;
      case "conversation.line": addFeed("w-lines", `<b>${ev.from.toUpperCase()}</b>: ${esc(ev.said)}<br><span class="muted">→ ${esc(ev.translation)}</span>`); break;
      case "pack.ready": forgeSay(`The sermon pack "${ev.title || "untitled"}" is ready under Sessions.`); break;
      case "error": addFeed("actions", `<span class="bad">${esc(ev.stage)}</span> · ${esc(ev.message)}`); break;
    }
  }

  // ---------------------------------------------------------------- setup
  function renderChecklist(items) {
    if (!items) return;
    $("checklist").innerHTML = items.map((i) => `<li class="${i.done ? "done" : ""}">${esc(i.label)}</li>`).join("");
  }
  async function loadSetup() {
    try {
      const h = await api("/api/hardware"); const r = h.report, e = h.estimate;
      const g = r.gpus.map((x) => `${esc(x.name)} (${Math.round(x.mem_total_mb / 1024)} GB)`).join(", ") || (r.jetson ? esc(r.jetson) : "no NVIDIA GPU");
      $("hw").innerHTML = `${esc(r.os)} · ${esc(r.arch)} · ${Math.round(r.ram_mb / 1024)} GB memory · ${g} · ${r.disk_free_gb} GB free<br>
        <b>About ${e.languages_low}–${e.languages_high} languages at once</b> <span class="muted">(${esc(e.note)})</span>
        ${r.warnings.map((w) => `<div class="warn">${esc(w)}</div>`).join("")}`;
    } catch (err) { $("hw").textContent = err.message; }
    try {
      const d = await api("/api/audio/devices");
      $("audio-dev").innerHTML = `<option value="default">Default input</option>` + d.devices.filter((x) => x.inputs > 0)
        .map((x) => `<option value="${x.index}" ${String(x.index) === String(d.current) ? "selected" : ""}>${x.hdmi ? "HDMI · " : ""}${esc(x.name)} (${x.inputs} ch)</option>`).join("");
      const h = d.devices.find((x) => x.hdmi && x.inputs > 0);
      if (h) forgeSay(`I found an HDMI capture input: ${h.name}. ${h.advice || "Choose it, set channel to -1 (mix both sides), then press Test input."}`);
    } catch (err) {}
  }
  $("audio-save").onclick = async () => { await api("/api/settings", { method: "POST", body: { audio: { input: $("audio-dev").value, channel: Number($("audio-ch").value) } } }); forgeSay("Saved. The new input is used at the next Start."); };
  $("audio-test").onclick = async () => { $("audio-result").textContent = "Listening…";
    try { const r = await api("/api/session/test", { method: "POST" });
      $("audio-result").textContent = r.ok ? `peak ${r.peak_db} dB · ${r.verdict}` : r.error; } catch (e) { $("audio-result").textContent = e.message; } refresh(); };
  $("wifi-save").onclick = async () => { await api("/api/settings", { method: "POST", body: { net: { ssid: $("ssid").value, wifi_password: $("wifipass").value } } }); loadShare(); forgeSay("Wi-Fi details saved. Print the new QR card from Share."); };

  // ---------------------------------------------------------------- prepare
  $("notes-save").onclick = async () => { const r = await api("/api/notes", { method: "POST", body: { text: $("notes").value } });
    $("notes-result").textContent = `${r.count} planned verse(s) found`; };
  function fillLangSelects() {
    const opts = LANGS.map((l) => `<option value="${l.code}">${esc(l.name)}</option>`).join("");
    ["gl-lang", "wa-lang", "wb-lang"].forEach((id) => ($(id).innerHTML = opts));
    $("wa-lang").value = "en"; $("wb-lang").value = "es";
  }
  $("gl-load").onclick = async () => { const g = await api("/api/glossary/" + $("gl-lang").value);
    $("gl-rows").innerHTML = ""; Object.entries(g.terms).forEach(([k, v]) => glRow(k, v.join(" / "))); };
  $("gl-add").onclick = () => glRow("", "");
  function glRow(k, v) { const tr = document.createElement("tr");
    tr.innerHTML = `<td><input value="${esc(k)}"></td><td><input value="${esc(v)}"></td><td><button class="ghost">✕</button></td>`;
    tr.querySelector("button").onclick = () => tr.remove(); $("gl-rows").appendChild(tr); }
  $("gl-save").onclick = async () => { const terms = {};
    $("gl-rows").querySelectorAll("tr").forEach((tr) => { const [a, b] = tr.querySelectorAll("input"); if (a.value.trim() && b.value.trim()) terms[a.value.trim()] = b.value.split("/").map((x) => x.trim()).filter(Boolean); });
    const r = await api("/api/glossary/" + $("gl-lang").value, { method: "POST", body: { terms } }); forgeSay(`Saved ${r.count} glossary terms.`); };

  // ---------------------------------------------------------------- languages
  function renderLanguages(l) {
    $("lang-cap").textContent = `Up to ${l.max_live} at once on this rig (the Conductor protects the delay). Tap to add or remove.`;
    $("lang-list").innerHTML = l.all.filter((x) => x.code !== l.source).map((x) =>
      `<button data-code="${x.code}" class="${l.enabled.includes(x.code) ? "on" : ""}">${esc(x.native)} <span class="small">${esc(x.name)}${l.voices[x.code] ? " 🔊" : ""}${x.tier !== "launch" ? " · " + x.tier : ""}</span></button>`).join("");
    $("lang-list").querySelectorAll("button").forEach((b) => (b.onclick = async () => {
      const on = b.classList.contains("on");
      await api("/api/languages/" + b.dataset.code, { method: on ? "DELETE" : "POST" }); renderLanguages(await api("/api/languages")); refresh(); }));
    api("/api/bibles").then((r) => ($("bible-list").innerHTML = r.bibles.length ? r.bibles.map((b) =>
      `<div><b>${esc(b.name)}</b> · ${esc(b.lang)} · ${b.verses} verses <span class="muted">· ${esc(b.license)}</span></div>`).join("") :
      `<span class="warn">No Bibles installed yet. Scripture cards will show references only.</span>`));
  }

  // ---------------------------------------------------------------- share
  async function loadShare() {
    const bust = "?t=" + Date.now();
    $("qr-wifi").src = "/api/qr/wifi.svg" + bust; $("qr-listen").src = "/api/qr/listen.svg" + bust;
    try { const info = await (await fetch("/api/public/info")).json(); $("share-title").textContent = info.name; } catch (e) {}
    if (status) $("qr-url").textContent = status.url;
  }

  // ---------------------------------------------------------------- sessions
  async function loadSessions() {
    const r = await api("/api/sessions");
    $("sess-list").innerHTML = r.sessions.length ? r.sessions.map((s) => s.locked ? `<div class="item">🔒 ${esc(s.id)}</div>` :
      `<div class="row"><b>${esc(s.title || s.id)}</b><span class="muted">${new Date((s.started || 0) * 1000).toLocaleString()} · ${s.sentences} lines · ${s.langs.join(", ")}</span>
       <button data-open="${s.id}">Open</button><button data-del="${s.id}" class="danger">Delete</button></div>`).join("") : `<p class="muted">No saved sessions.</p>`;
    $("sess-list").querySelectorAll("[data-open]").forEach((b) => (b.onclick = () => openSession(b.dataset.open)));
    $("sess-list").querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => { if (confirm("Delete this session for good?")) { await api("/api/sessions/" + b.dataset.del, { method: "DELETE" }); loadSessions(); } }));
  }
  async function openSession(id) {
    const s = await api("/api/sessions/" + id); const v = $("sess-view"); v.classList.remove("hidden");
    const p = s.pack;
    v.innerHTML = `<h2>${esc(s.title || s.id)}</h2>` + (p ? `<h3>Summary</h3><p>${esc(p.summary)}</p>
      <h3>Key points</h3><ul>${(p.key_points || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      <h3>Scripture read</h3><p>${esc((p.verses || []).join(", ") || "none")}</p>
      <h3>Discussion questions</h3><ol>${(p.questions || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ol>
      <h3>Prayer</h3><ul>${(p.prayer || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` :
      `<button id="mkpack" class="primary">Write sermon pack</button>`) +
      `<h3>Transcript</h3><div class="feed mono">${s.transcript.map((x) => `<div>${esc(x.text)}</div>`).join("")}</div>`;
    $("mkpack")?.addEventListener("click", async () => { forgeSay("Writing the sermon pack…"); try { await api(`/api/sessions/${id}/pack`, { method: "POST" }); openSession(id); } catch (e) { forgeSay(e.message); } });
  }

  // ---------------------------------------------------------------- whisper mode
  async function loadWhisper() {
    try { const d = await api("/api/audio/devices");
      const ins = `<option value="default">Default input</option>` + d.devices.filter((x) => x.inputs > 0).map((x) => `<option value="${x.index}">${esc(x.name)}</option>`).join("");
      const outs = `<option value="">Screen only</option>` + d.devices.filter((x) => x.outputs > 0).map((x) => `<option value="${x.index}">${esc(x.name)}</option>`).join("");
      $("wa-in").innerHTML = $("wb-in").innerHTML = ins; $("wa-out").innerHTML = $("wb-out").innerHTML = outs; } catch (e) {}
  }
  $("w-start").onclick = async () => { try { await api("/api/conversation/start", { method: "POST", body: { consent: $("w-consent").checked,
      a: { lang: $("wa-lang").value, input: $("wa-in").value, channel: Number($("wa-ch").value), output: $("wa-out").value },
      b: { lang: $("wb-lang").value, input: $("wb-in").value, channel: Number($("wb-ch").value), output: $("wb-out").value } } }); refresh(); } catch (e) { forgeSay(e.message); } };
  $("w-stop").onclick = async () => { await api("/api/conversation/stop", { method: "POST" }); refresh(); };

  // ---------------------------------------------------------------- library
  $("lib-ask").onclick = async () => { $("lib-out").innerHTML = "<p class='muted'>Searching the library…</p>";
    const r = await api("/api/library/ask", { method: "POST", body: { q: $("lib-q").value } });
    $("lib-out").innerHTML = `<p>${esc(r.answer)}</p>` + r.quotes.map((q) => `<blockquote class="card">${esc(q.text)}<div class="muted small">— ${esc(q.citation)}</div></blockquote>`).join(""); };

  // ---------------------------------------------------------------- privacy
  $("p-save").onclick = async () => { await api("/api/settings", { method: "POST", body: { privacy: { memory_only: $("p-memory").checked,
      no_trace_listener: $("p-trace").checked, keep_days: Number($("p-days").value || 0), neutral_ssid: $("p-ssid").value }, box: { mode: $("p-mode").value } } });
    forgeSay("Privacy settings saved."); };
  $("radio-off").onclick = async () => { if (!confirm("Turn off Wi-Fi and Bluetooth? Phones will disconnect.")) return;
    const r = await api("/api/radio/off", { method: "POST" }); $("radio-res").textContent = r.done.join(" · "); };
  $("w-go").onclick = async () => { if (!confirm("Wipe now? This cannot be undone.")) return;
    try { const r = await api("/api/wipe", { method: "POST", body: { pin: $("w-pin").value, confirm: $("w-confirm").value, full: $("w-full").checked } });
      $("w-res").textContent = r.done.join("\n"); token = null; sessionStorageSet("pbox.t", null); setTimeout(() => location.reload(), 2500);
    } catch (e) { $("w-res").textContent = e.message; } };

  // ---------------------------------------------------------------- system
  async function loadSystem() {
    const s = await api("/api/status");
    $("agents").innerHTML = s.agents.map((a) => `<div class="lc"><b>${esc(a.title)}</b> <span class="pill ${a.state === "running" ? "good" : ""}">${esc(a.state)}</span>
      ${a.last_error ? `<div class="bad small">${esc(a.last_error)}</div>` : ""}
      ${a.servers ? Object.entries(a.servers).map(([n, v]) => `<div class="small">${esc(n)}: ${v.healthy ? "✓ ready" : v.gave_up ? "✕ stopped" : "… loading"}</div>`).join("") : ""}
      ${a.probes ? Object.entries(a.probes).map(([n, v]) => `<div class="small">${esc(n)}: ${v ? "✓" : "✕"}</div>`).join("") : ""}
      ${(a.recent || []).slice(-2).map((r) => `<div class="small muted">${esc(r.what)}</div>`).join("")}</div>`).join("");
    $("ver").textContent = `Pentecost Box ${s.version} · profile ${s.profile} · ${s.memory_only ? "memory only" : "saves encrypted"}`;
  }

  // ---------------------------------------------------------------- Forge
  function forgeMsg(cls, html) { const d = document.createElement("div"); d.className = "msg " + cls; d.innerHTML = html; $("forge-chat").appendChild(d); $("forge-chat").scrollTop = 1e9; return d; }
  function forgeSay(text) { forgeMsg("forge", esc(text)); }
  function showTip(t) { const d = document.createElement("div"); d.className = "tip " + (t.level || "");
    d.innerHTML = esc(t.text); (t.actions || []).forEach((a) => d.appendChild(actionButton(a)));
    $("forge-tips").prepend(d); while ($("forge-tips").children.length > 6) $("forge-tips").lastChild.remove(); }
  function actionButton(a) { const b = document.createElement("button"); b.textContent = a.label || a.tool; b.className = "small";
    b.onclick = async () => { b.disabled = true; try { const r = await api("/api/forge/action", { method: "POST", body: { tool: a.tool, args: a.args || {} } });
      forgeSay(summarize(a.tool, r.result)); refresh(); } catch (e) { forgeSay(e.message); b.disabled = false; } }; return b; }
  function summarize(tool, r) {
    if (tool === "run_audio_test" && r) return r.ok ? `Input peak ${r.peak_db} dB: ${r.verdict}.` : `Audio test failed: ${r.error}`;
    if (tool === "show_qr") { document.querySelector('[data-view="share"]').click(); return "Here are the QR codes."; }
    if (r && r.ok) return "Done.";
    return "Result: " + JSON.stringify(r).slice(0, 400);
  }
  $("forge-form").onsubmit = async (e) => { e.preventDefault(); const q = $("forge-q").value.trim(); if (!q) return; $("forge-q").value = "";
    forgeMsg("me", esc(q)); const wait = forgeMsg("forge", "<span class='muted'>Checking the box…</span>");
    try { const r = await api("/api/forge/ask", { method: "POST", body: { q } });
      wait.innerHTML = esc(r.reply);
      if (r.actions?.length) { const acts = document.createElement("div"); acts.className = "acts"; r.actions.forEach((a) => acts.appendChild(actionButton(a))); wait.appendChild(acts); }
      if (r.sources?.length) { const s = document.createElement("div"); s.className = "src"; s.textContent = "From the manual: " + r.sources.join(" · "); wait.appendChild(s); }
    } catch (err) { wait.textContent = err.message; } };
  document.querySelectorAll(".quick [data-q]").forEach((b) => (b.onclick = () => { $("forge-q").value = b.dataset.q; $("forge-form").requestSubmit(); }));
  const forgeBtn = () => { const m = $("forge").classList.contains("min"); $("forge-toggle").textContent = m ? "+" : "–"; $("forge-toggle").setAttribute("aria-label", m ? "Open Forge" : "Minimize Forge"); };
  $("forge-toggle").onclick = () => { $("forge").classList.toggle("min"); forgeBtn(); };
  async function forgeTips() { try { const r = await api("/api/forge/tips"); r.tips.forEach(showTip);
      const next = r.setup.find((s) => !s.done);
      forgeSay(next ? `Hi, I'm Forge. Next step to get ready: ${next.label}. Ask me anything about the box.` : "Hi, I'm Forge. Everything is set up. Press Start when the service begins."); } catch (e) {} }

  boot().catch((e) => { $("gate").classList.remove("hidden"); $("gate-err").textContent = e.message; });
})();
