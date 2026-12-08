// Pentecost Box pastor console. Plain JavaScript, served by the box, works with no internet.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  let token = sessionStorageGet("pbox.t"), LANGS = [], status = null, ws = null;

  function sessionStorageGet(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } }
  function sessionStorageSet(k, v) { try { v ? sessionStorage.setItem(k, v) : sessionStorage.removeItem(k); } catch (e) {} }
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  async function api(path, opts = {}) {
    let r;
    try {
      r = await fetch(path, { ...opts, headers: { "content-type": "application/json", ...(token ? { authorization: "Bearer " + token } : {}), ...(opts.headers || {}) },
        body: opts.body && typeof opts.body !== "string" ? JSON.stringify(opts.body) : opts.body });
    } catch (e) { throw new Error(t("console.can_t_reach_the_computer")); }
    if (r.status === 401 && !path.startsWith("/api/auth")) { showGate(); throw new Error(t("console.please_type_your_pin_again")); }
    const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
    if (!r.ok) throw new Error(friendly(data.detail || data || r.statusText, r.status));
    return data;
  }
  // Turn a technical message into one that says what happened and what to do next.
  function friendly(msg, code) {
    const m = typeof msg === "string" ? msg : JSON.stringify(msg);
    const table = [
      [/wrong pin/i, t("console.that_pin_isn_t_right")],
      [/too many|rate/i, t("console.too_many_tries_wait_a")],
      [/already set/i, t("console.a_pin_is_already_set")],
      [/at least 6 digits/i, t("console.please_use_at_least_6")],
      [/portaudio|no audio|no input|device|sounddevice|input stream/i, t("console.the_box_can_t_open")],
      [/not ready|loading|starting/i, t("console.the_box_is_still_getting")],
      [/max|limit|too many languages/i, t("console.that_is_more_languages_than")],
      [/consent/i, t("console.both_people_need_to_agree")],
    ];
    for (const [re, out] of table) if (re.test(m)) return out;
    if (code >= 500) return t("console.something_went_wrong_inside_the");
    return m;
  }
  const langName = (c) => (LANGS.find((l) => l.code === c) || { name: c }).name;

  // ---------------------------------------------------------------- sign in
  async function boot() {
    let saved = "";
    try { saved = (await (await fetch("/api/public/info", { cache: "no-store" })).json()).ui_language || ""; } catch (e) {}
    await PBI18N.init({ saved });
    fillUiLangSelects();
    const st = await api("/api/auth/state");
    if (st.signed_in && token) return enter();
    showGate(!st.initialized);
  }
  let firstRun = false;
  function showGate(first) {
    if (first !== undefined) firstRun = first;
    $("shell").classList.add("hidden"); $("gate").classList.remove("hidden");
    $("gate-step").classList.toggle("hidden", !firstRun); $("gate-step").textContent = t("console.step_n_of_m", { n: 1, m: 6 });
    $("gate-title").textContent = firstRun ? t("console.welcome_let_s_get_you") : t("console.welcome_back");
    $("gate-msg").textContent = firstRun ? t("console.first_choose_a_pin_pick") : t("console.type_your_pin_to_open");
    $("pin2").classList.toggle("hidden", !firstRun); $("gate-go").textContent = firstRun ? t("console.save_my_pin_and_continue") : t("console.open");
    $("pin").focus();
  }
  $("gate-go").onclick = async () => {
    $("gate-err").textContent = "";
    try {
      if (firstRun && $("pin").value !== $("pin2").value) throw new Error(t("console.the_two_pins_are_different"));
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
    fillLangSelects(); connectFeed(); await refresh(); loadSetup(); renderLanguages(l); loadShare(); forgeTips();
    setInterval(refresh, 4000);
    if (status && status.wizard_done === false) openWizard(firstRun);
  }

  // ---------------------------------------------------------------- navigation
  document.querySelectorAll(".nav [data-view]").forEach((b) => (b.onclick = () => {
    document.querySelectorAll(".nav [data-view]").forEach((x) => x.classList.toggle("on", x === b));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("hidden", v.id !== "v-" + b.dataset.view));
    ({ setup: loadSetup, sessions: loadSessions, share: loadShare, languages: async () => renderLanguages(await api("/api/languages")),
       system: loadSystem, whisper: loadWhisper })[b.dataset.view]?.();
  }));

  // ---------------------------------------------------------------- live
  let lastScripture = "";
  const CAPS = {};             // latest caption per language (memory only)
  let srcChoice = null;        // null = not touched yet, follow the box
  const srcValue = () => (document.querySelector('input[name="src"]:checked') || {}).value || "";
  document.querySelectorAll('input[name="src"]').forEach((r) => (r.onchange = () => { srcChoice = r.value; paintSource(); }));
  $("btn-start").onclick = async () => {
    const b = $("btn-start"); b.disabled = true;
    try { const src = srcValue(); await api("/api/session/start", { method: "POST", body: src ? { source: src } : {} });
      if (src === "pulpit" && !(status && status.pulpit && status.pulpit.active)) forgeSay(t("console.using_a_phone_as_the_2"));
      refresh(); } catch (e) { forgeSay(e.message); } finally { b.disabled = false; } };
  $("btn-stop").onclick = async () => { if (!confirm(t("console.end_the_service_for_everyone"))) return;
    try { await api("/api/session/stop", { method: "POST" }); forgeSay(t("console.the_service_has_ended_and")); } catch (e) { forgeSay(e.message); } refresh(); };
  $("notice-send").onclick = async () => { const txt = $("notice-text").value.trim(); if (!txt) { forgeSay(t("console.type_the_message_first_then")); return; }
    try { await api("/api/notice", { method: "POST", body: { text: txt } }); $("notice-text").value = ""; forgeSay(t("console.sent_everyone_listening_now_sees")); } catch (e) { forgeSay(e.message); } };
  $("pin-show").onchange = (e) => { $("pin").type = $("pin2").type = e.target.checked ? "text" : "password"; };

  const lazyT = (keys) => new Proxy(keys, { get: (o, k) => (typeof k === "string" && k in o ? t(o[k]) : undefined) });
  // keys, read in the current screen language each time (the locale file loads after this script)
  const PLAIN_ERR = lazyT({ tts: "console.one_of_the_voices_had", mt: "console.a_sentence_could_not_be", asr: "console.the_box_could_not_make" });
  // keys, read in the current screen language each time (the locale file loads after this script)
  const STAGE = lazyT({ speech: "console.hearing_the_speaker", translator: "console.translating", "translator-fast": "console.quick_translating", assistant: "console.sermon_helper", voice: "console.speaking_voice" });
  const fmtS = (x) => (x ? x.toFixed(1) + " s" : "—");
  const fmtUp = (s) => { if (!s) return "—"; const m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} m` : `${m} m ${Math.floor(s % 60)} s`; };
  function srcLabel(spec) {
    if (!spec || spec === "default") return t("console.this_computer_s_microphone");
    if (spec === "pulpit") return t("console.a_phone_used_as_the");
    if (/^(file|file-fast|ffmpeg):/.test(spec)) return t("console.practice_recording") + spec.replace(/^[a-z-]+:/, "").split(/[\\/]/).pop();
    if (spec === "silence") return t("console.silence_test_only");
    return t("console.microphone_number") + spec;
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
    $("src-pulpit").textContent = pu.sending ? (pu.muted ? t("console.connected_muted") : t("console.connected_sending")) : pu.active ? t("console.connected_waiting") : t("console.not_connected");
    $("src-now").textContent = live ? t("console.listening_to") + srcLabel(cur) + (cur === "pulpit" && !pu.sending ? t("console.waiting_for_the_phone_to") : "") : "";
  }

  async function refresh() {
    try { status = await api("/api/status"); } catch (e) { return; }
    const live = status.live;
    $("live-state").textContent = live ? t("console.live_now") : status.conversation ? t("console.two_person_chat") : t("console.not_started");
    $("live-state").classList.toggle("live", live);
    const total = Object.values(status.listeners || {}).reduce((a, c) => a + c.total, 0);
    const pl = status.preacher_language || {}, plName = pl.current ? langName(pl.current) : "";
    $("live-sub").textContent = live ? `${total} ${total === 1 ? t("console.person_is") : t("console.people_are")} listening` + (plName ? ` · Hearing ${plName}${pl.mode === "auto" ? " (auto-detected)" : ""}` : pl.mode === "auto" ? t("console.listening_for_the_language") : "") :
      status.servers_ready ? t("console.ready_when_the_service_begins") : t("console.getting_ready_this_takes_a");
    $("btn-start").classList.toggle("hidden", live); $("btn-stop").classList.toggle("hidden", !live);
    const nm = status.network_mode || "field";
    $("net-badge").className = "pill net " + (nm === "field" ? "field good" : "connected warn");
    $("net-text").textContent = nm === "field" ? t("console.private_never_goes_online") : t("console.online_mode_is_on");
    $("net-badge").title = nm === "field" ? t("console.the_box_never_connects_to") : t("console.the_box_may_connect_to");
    const h = status.https || {};
    $("https-badge").className = "pill " + (h.enabled ? (h.lan ? "good" : "warn") : "");
    $("https-text").textContent = h.enabled ? (h.lan ? t("console.phone_as_microphone_ready") : t("console.phone_as_microphone_not_on")) : t("console.phone_as_microphone_off");
    $("total-badge").className = "pill " + (live ? "live" : "");
    $("total-text").textContent = `${total} listening`;
    paintNext();
    const ls = Object.values(status.engine?.langs || {});
    const worst = (k) => ls.reduce((a, v) => Math.max(a, v[k] || 0), 0);
    $("st-listeners").textContent = total; $("st-p50").textContent = live ? fmtS(worst("p50")) : "—";
    $("st-p95").textContent = live ? fmtS(worst("p95")) : "—"; $("st-uptime").textContent = live ? fmtUp(status.engine.uptime_s) : "—";
    $("health").innerHTML = Object.entries(status.stages || {}).map(([n, ok]) =>
      `<span class="pill ${ok ? "good" : "bad"}"><span class="dot"></span>${esc(STAGE[n] || n)}: ${ok ? "working" : t("console.not_working")}</span>`).join("") ||
      `<span class="muted small">${t("console.still_starting_up")}</span>`;
    if (!live) setLevel(null);
    paintSource();
    renderLangCards(status);
    renderChecklist(status.setup);
  }
  function setLevel(db) {
    if (db === null || db === undefined) { $("meter-bar").style.width = "0%"; $("level-db").textContent = "—"; return; }
    const pct = Math.max(0, Math.min(100, (db + 70) * (100 / 70)));
    $("meter-bar").style.width = pct + "%"; const wm = $("wz-meter"); if (wm) wm.style.width = pct + "%";
    $("level-db").textContent = db <= -100 || db < -60 ? "silent" : db < -40 ? t("console.very_quiet") : db < -8 ? "good" : t("console.too_loud"); $("level-db").title = db.toFixed(0) + " dB";
  }

  function renderLangCards(st) {
    const box = $("lang-cards"); const langs = st.engine?.langs || {};
    const codes = st.live ? Object.keys(langs) : st.enabled;
    box.innerHTML = codes.map((c) => {
      const v = langs[c] || {}; const n = (st.listeners[c] || {}).total || 0, a = (st.listeners[c] || {}).audio || 0;
      const p95 = v.p95 || 0, pct = Math.min(100, (p95 / 5) * 100), cls = p95 > 3 ? "bad" : p95 > 2.2 ? "warn" : "";
      const tags = [v.fallback ? t("console.quick_mode") : "", v.tts ? t("console.voice_on") : "", v.paused ? t("console.paused_to_catch_up") : "", v.glossary_misses ? `${v.glossary_misses} words to check` : ""].filter(Boolean);
      const l = LANGS.find((x) => x.code === c) || {};
      return `<div class="lc" data-lang="${esc(c)}"><div class="top"><b>${esc(langName(c))}</b><span class="muted small">${esc(l.native || "")}</span></div>
        <div class="nums"><span><strong>${n}</strong> ${t("console.reading_word")}</span><span><strong>${a}</strong> ${t("console.listening_word")}</span>${st.live ? `<span>${t("console.wait_word")} <strong>${(v.p50 || 0).toFixed(1)}</strong> ${t("console.seconds_short")}</span>` : ""}</div>
        <div class="bar" title="${t("console.how_long_the_slowest_words")}"><i class="${cls}" style="width:${pct}%"></i></div>
        <div class="cap" dir="${l.rtl ? "rtl" : "auto"}" lang="${esc(c)}">${esc(CAPS[c] || "")}</div>
        ${tags.length ? `<div class="small">${tags.map((t) => `<span class="pill">${esc(t)}</span>`).join(" ")}</div>` : ""}</div>`;
    }).join("");
  }
  function setCaption(lang, text) {
    CAPS[lang] = text;
    const el = document.querySelector(`.lc[data-lang="${CSS.escape(lang)}"] .cap`); if (el) el.textContent = text;
  }

  function textNode(s) { return document.createTextNode(s == null ? "" : String(s)); }
  function span(className, text) {
    const s = document.createElement("span");
    if (className) s.className = className;
    if (text != null) s.textContent = String(text);
    return s;
  }
  // Live lines from the WebSocket are inserted as text, never as HTML.
  function addFeed(id, content, max = 80) {
    const f = $(id); if (!f) return;
    const d = document.createElement("div"); d.className = "item";
    if (content instanceof Node) d.appendChild(content);
    else d.textContent = content == null ? "" : String(content);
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
      case "sentence": {
        const row = document.createElement("span");
        row.appendChild(textNode(ev.text));
        if (ev.conf < 0.5) row.appendChild(span("warn", " " + t("console.unsure")));
        addFeed("transcript", row);
        break;
      }
      case "scripture.card": if (ev.label !== lastScripture) { lastScripture = ev.label;
        const row = document.createElement("span");
        const title = document.createElement("b"); title.textContent = ev.label || ""; row.appendChild(title);
        const kind = ev.kind === "spoken" ? t("console.read_aloud") : ev.kind === "notes" ? t("console.from_your_notes") : "";
        if (kind) { row.appendChild(textNode(" ")); row.appendChild(span("muted small", kind)); }
        addFeed("scripture-feed", row, 30); } break;
      case "agent.action": {
        const row = document.createElement("span");
        const levelClass = ev.level === "error" ? "bad" : ev.level === "warn" ? "warn" : "muted";
        row.appendChild(span(levelClass, ev.agent));
        row.appendChild(textNode(" · " + (ev.what || "") + " "));
        row.appendChild(span("muted", "— " + (ev.why || "")));
        addFeed("actions", row);
        break;
      }
      case "forge.tip": showTip(ev); break;
      case "conversation.line": {
        const row = document.createElement("span");
        const who = document.createElement("b"); who.textContent = String(ev.from || "").toUpperCase(); row.appendChild(who);
        row.appendChild(textNode(": " + (ev.said || "")));
        row.appendChild(document.createElement("br"));
        row.appendChild(span("muted", "→ " + (ev.translation || "")));
        addFeed("w-lines", row);
        break;
      }
      case "pack.ready": forgeSay(`Your sermon summary is ready${ev.title ? ` ("${ev.title}")` : ""}. Find it under Past services.`); break;
      case "error": {
        const row = document.createElement("span");
        row.appendChild(span("bad", ev.stage));
        row.appendChild(textNode(" · " + (ev.message || "")));
        addFeed("actions", row);
        if (ev.stage === "tts" || ev.stage === "mt" || ev.stage === "asr") forgeSay(PLAIN_ERR[ev.stage]);
        break;
      }
    }
  }

  // ---------------------------------------------------------------- setup
  // keys, read in the current screen language each time (the locale file loads after this script)
  const PLAIN_STEP = lazyT({ pin: "console.choose_your_pin", models: "console.the_box_has_finished_starting", audio: "console.pick_the_microphone_and_check", langs: "console.choose_the_languages_for_your", bibles: "console.bibles_are_installed_so_verses", wifi: "console.show_the_qr_codes_so_3", test: "console.do_a_one_minute_practice" });
  function renderChecklist(items) {
    if (!items) return;
    $("checklist").innerHTML = items.map((i) => `<li class="${i.done ? "done" : ""}">${esc(PLAIN_STEP[i.id] || i.label)} ${i.done ? "" : '<span class="todo">' + t("console.to_do") + '</span>'}</li>`).join("");
  }
  async function loadSetup() {
    try {
      const h = await api("/api/hardware"); const r = h.report, e = h.estimate;
      const g = r.gpus.map((x) => `${esc(x.name)} (${Math.round(x.mem_total_mb / 1024)} GB)`).join(", ") || (r.jetson ? esc(r.jetson) : t("console.no_nvidia_gpu"));
      $("hw").innerHTML = `${esc(r.os)} · ${esc(r.arch)} · ${Math.round(r.ram_mb / 1024)} ${t("console.gb_memory")} · ${g} · ${r.disk_free_gb} ${t("console.gb_free")}<br>
        <b>${t("console.hw_capacity", { low: e.languages_low, high: e.languages_high })}</b> <span class="muted">${esc(e.note)}</span>
        ${r.warnings.map((w) => `<div class="warn">${esc(w)}</div>`).join("")}`;
    } catch (err) { $("hw").textContent = err.message; }
    try {
      const d = await api("/api/audio/devices");
      $("audio-dev").innerHTML = `<option value="default">${t("console.the_computer_s_usual")}</option>` + d.devices.filter((x) => x.inputs > 0)
        .map((x) => `<option value="${x.index}" ${String(x.index) === String(d.current) ? "selected" : ""}>${x.hdmi ? t("console.video_capture") : ""}${esc(x.name)}</option>`).join("");
      const h = d.devices.find((x) => x.hdmi && x.inputs > 0);
      if (h) forgeSay(`I found a video capture box: ${h.name}. If your sound mixer plugs into it, choose it in the list, then press Test the microphone.`);
    } catch (err) {}
  }
  const verdictText = (v) => ({ good: t("console.good_sound_is_coming_in"), silent: t("console.we_hear_nothing_check_the"), quiet: t("console.very_quiet_turn_the_volume"), "too loud": t("console.too_loud_turn_the_volume") }[v] || v);
  $("audio-save").onclick = async () => { await api("/api/settings", { method: "POST", body: { audio: { input: $("audio-dev").value, channel: Number($("audio-ch").value) } } }); forgeSay(t("console.saved_this_microphone_will_be")); };
  $("audio-test").onclick = async () => { $("audio-result").textContent = t("console.listening_for_3_seconds_please");
    try { const r = await api("/api/session/test", { method: "POST" });
      $("audio-result").textContent = r.ok ? verdictText(r.verdict) : t("console.the_test_did_not_work") + friendly(r.error || t("console.please_try_again")); } catch (e) { $("audio-result").textContent = e.message; } refresh(); };
  $("wifi-save").onclick = async () => { await api("/api/settings", { method: "POST", body: { net: { ssid: $("ssid").value, wifi_password: $("wifipass").value } } }); loadShare(); forgeSay(t("console.wi_fi_details_saved_the")); };

  // ---------------------------------------------------------------- prepare
  $("notes-save").onclick = async () => { const r = await api("/api/notes", { method: "POST", body: { text: $("notes").value } });
    $("notes-result").textContent = r.count ? `Saved. ${r.count} verse${r.count === 1 ? "" : "s"} found in your notes.` : t("console.saved_no_bible_verses_were"); };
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
    const r = await api("/api/glossary/" + $("gl-lang").value, { method: "POST", body: { terms } }); forgeSay(`Saved ${r.count} word${r.count === 1 ? "" : "s"}.`); };

  // ---------------------------------------------------------------- languages
  function renderLanguages(l) {
    fillSrcSelect($("src-lang"), l);
    $("lang-cap").textContent = t("console.lang_capacity_note", { max: l.max_live });
    $("lang-list").innerHTML = l.all.map((x) =>
      `<button data-code="${x.code}" class="${l.enabled.includes(x.code) ? "on" : ""}">${esc(x.native)} <span class="small">${esc(x.name)}${l.voices[x.code] ? " 🔊" : ""}${x.tier !== "launch" ? t("console.newer_less_tested") : ""}</span></button>`).join("");
    $("lang-list").querySelectorAll("button").forEach((b) => (b.onclick = async () => {
      const on = b.classList.contains("on");
      await api("/api/languages/" + b.dataset.code, { method: on ? "DELETE" : "POST" }); renderLanguages(await api("/api/languages")); refresh(); }));
    api("/api/bibles").then((r) => ($("bible-list").innerHTML = r.bibles.length ? r.bibles.map((b) =>
      `<div><b>${esc(b.name)}</b> · ${esc(b.lang)} · ${b.verses} verses <span class="muted">· ${esc(b.license)}</span></div>`).join("") :
      `<span class="warn">${t("console.no_bibles_installed")}</span>`));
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
      `<div class="row"><b>${esc(s.title || (t("console.service_on") + new Date((s.started || 0) * 1000).toLocaleDateString()))}</b><span class="muted">${new Date((s.started || 0) * 1000).toLocaleString()} · ${s.langs.map(langName).join(", ")}</span>
       <button data-open="${s.id}">${t("console.open")}</button><button data-del="${s.id}" class="danger">${t("console.erase")}</button></div>`).join("") : `<p class="muted">${t("console.nothing_here_yet")}</p>`;
    $("sess-list").querySelectorAll("[data-open]").forEach((b) => (b.onclick = () => openSession(b.dataset.open)));
    $("sess-list").querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => { if (confirm(t("console.erase_this_saved_service_for"))) { await api("/api/sessions/" + b.dataset.del, { method: "DELETE" }); loadSessions(); } }));
  }
  async function openSession(id) {
    const s = await api("/api/sessions/" + id); const v = $("sess-view"); v.classList.remove("hidden");
    const p = s.pack;
    v.innerHTML = `<h2>${esc(s.title || (t("console.service_on") + new Date((s.started || 0) * 1000).toLocaleDateString()))}</h2>` + (p ? `<h3>${t("console.summary")}</h3><p>${esc(p.summary)}</p>
      <h3>${t("console.main_points")}</h3><ul>${(p.key_points || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      <h3>${t("console.bible_verses_read")}</h3><p>${esc((p.verses || []).join(", ") || t("console.none_word"))}</p>
      <h3>${t("console.discussion_questions")}</h3><ol>${(p.questions || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ol>
      <h3>${t("console.prayer")}</h3><ul>${(p.prayer || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` :
      `<button id="mkpack" class="primary">${t("console.write_a_summary")}</button>`) +
      `<h3>${t("console.everything_that_was_said")}</h3><div class="feed mono">${s.transcript.map((x) => `<div>${esc(x.text)}</div>`).join("")}</div>`;
    $("mkpack")?.addEventListener("click", async () => { forgeSay(t("console.writing_your_sermon_summary_this")); try { await api(`/api/sessions/${id}/pack`, { method: "POST" }); openSession(id); } catch (e) { forgeSay(e.message); } });
  }

  // ---------------------------------------------------------------- whisper mode
  async function loadWhisper() {
    try { const d = await api("/api/audio/devices");
      const ins = `<option value="default">${t("console.the_computer_s_usual")}</option>` + d.devices.filter((x) => x.inputs > 0).map((x) => `<option value="${x.index}">${esc(x.name)}</option>`).join("");
      const outs = `<option value="">${t("console.show_on_screen_only")}</option>` + d.devices.filter((x) => x.outputs > 0).map((x) => `<option value="${x.index}">${esc(x.name)}</option>`).join("");
      $("wa-in").innerHTML = $("wb-in").innerHTML = ins; $("wa-out").innerHTML = $("wb-out").innerHTML = outs; } catch (e) {}
  }
  $("w-start").onclick = async () => { try { await api("/api/conversation/start", { method: "POST", body: { consent: $("w-consent").checked,
      a: { lang: $("wa-lang").value, input: $("wa-in").value, channel: Number($("wa-ch").value), output: $("wa-out").value },
      b: { lang: $("wb-lang").value, input: $("wb-in").value, channel: Number($("wb-ch").value), output: $("wb-out").value } } }); refresh(); } catch (e) { forgeSay(e.message); } };
  $("w-stop").onclick = async () => { await api("/api/conversation/stop", { method: "POST" }); refresh(); };

  // ---------------------------------------------------------------- library
  $("lib-ask").onclick = async () => { $("lib-out").innerHTML = `<p class='muted'>${t("console.searching_the_library")}</p>`;
    const r = await api("/api/library/ask", { method: "POST", body: { q: $("lib-q").value } });
    $("lib-out").innerHTML = `<p>${esc(r.answer)}</p>` + r.quotes.map((q) => `<blockquote class="card">${esc(q.text)}<div class="muted small">— ${esc(q.citation)}</div></blockquote>`).join(""); };

  // ---------------------------------------------------------------- privacy
  $("p-save").onclick = async () => { await api("/api/settings", { method: "POST", body: { privacy: { memory_only: $("p-memory").checked,
      no_trace_listener: $("p-trace").checked, keep_days: Number($("p-days").value || 0), neutral_ssid: $("p-ssid").value }, box: { mode: $("p-mode").value } } });
    forgeSay("Saved."); };
  $("radio-off").onclick = async () => { if (!confirm(t("console.turn_off_wi_fi_and_2"))) return;
    const r = await api("/api/radio/off", { method: "POST" }); $("radio-res").textContent = r.done.join(" · "); };
  $("w-go").onclick = async () => { if (!confirm(t("console.erase_now_this_cannot_be"))) return;
    try { const r = await api("/api/wipe", { method: "POST", body: { pin: $("w-pin").value, confirm: $("w-confirm").value, full: $("w-full").checked } });
      $("w-res").textContent = r.done.join("\n"); token = null; sessionStorageSet("pbox.t", null); setTimeout(() => location.reload(), 2500);
    } catch (e) { $("w-res").textContent = e.message; } };

  // ---------------------------------------------------------------- system
  async function loadSystem() {
    const s = await api("/api/status");
    $("agents").innerHTML = s.agents.map((a) => `<div class="lc"><b>${esc(a.title)}</b> <span class="pill ${a.state === "running" ? "good" : ""}">${esc(a.state)}</span>
      ${a.last_error ? `<div class="bad small">${esc(a.last_error)}</div>` : ""}
      ${a.servers ? Object.entries(a.servers).map(([n, v]) => `<div class="small">${esc(STAGE[n] || n)}: ${v.healthy ? t("console.working") : v.gave_up ? t("console.stopped") : t("console.starting")}</div>`).join("") : ""}
      ${a.probes ? Object.entries(a.probes).map(([n, v]) => `<div class="small">${esc(n)}: ${v ? "✓" : "✕"}</div>`).join("") : ""}
      ${(a.recent || []).slice(-2).map((r) => `<div class="small muted">${esc(r.what)}</div>`).join("")}</div>`).join("");
    $("ver").textContent = `Pentecost Box ${s.version} · ${s.profile} · ${s.memory_only ? t("console.saves_nothing") : t("console.saves_services_locked_with_your")}`;
    const h = s.https || {}, nm = s.network_mode === "field";
    $("sys-links").innerHTML = [`<span class="pill ${nm ? "good" : "warn"}"><span class="dot"></span>${nm ? t("console.never_goes_online") : t("console.online_mode_is_on")}</span>`,
      `<span class="pill ${h.enabled ? (h.lan ? "good" : "warn") : ""}"><span class="dot"></span>${h.enabled ? (h.lan ? t("console.phone_mic_secure_link", { port: h.port }) : t("console.phone_mic_after_approval", { port: h.port })) : t("console.using_a_phone_as_the")}</span>`,
      `<span class="pill"><span class="dot"></span>${t("console.address_for_listeners", { url: esc(s.url) })}</span>`].join("");
  }

  // ---------------------------------------------------------------- Forge
  function forgeMsg(cls, html) { const d = document.createElement("div"); d.className = "msg " + cls; d.innerHTML = html; $("forge-chat").appendChild(d); $("forge-chat").scrollTop = 1e9; return d; }
  function forgeSay(text) { forgeMsg("forge", esc(text)); }
  function showTip(tip) { const d = document.createElement("div"); d.className = "tip " + (tip.level === "error" || tip.level === "warn" ? tip.level : "");
    d.textContent = tip.text || ""; (tip.actions || []).forEach((a) => d.appendChild(actionButton(a)));
    $("forge-tips").prepend(d); while ($("forge-tips").children.length > 6) $("forge-tips").lastChild.remove(); }
  function actionButton(a) { const b = document.createElement("button"); b.textContent = a.label || a.tool; b.className = "small";
    b.onclick = async () => { b.disabled = true; try { const r = await api("/api/forge/action", { method: "POST", body: { tool: a.tool, args: a.args || {} } });
      forgeSay(summarize(a.tool, r.result)); refresh(); } catch (e) { forgeSay(e.message); b.disabled = false; } }; return b; }
  function summarize(tool, r) {
    if (tool === "run_audio_test" && r) return r.ok ? `Input peak ${r.peak_db} dB: ${r.verdict}.` : `Audio test failed: ${r.error}`;
    if (tool === "show_qr") { document.querySelector('[data-view="share"]').click(); return t("console.here_are_the_qr_codes"); }
    if (r && r.ok) return "Done.";
    return t("console.result_label") + " " + JSON.stringify(r).slice(0, 400);
  }
  $("forge-form").onsubmit = async (e) => { e.preventDefault(); const q = $("forge-q").value.trim(); if (!q) return; $("forge-q").value = "";
    forgeMsg("me", esc(q)); const wait = forgeMsg("forge", `<span class='muted'>${t("console.one_moment")}</span>`);
    try { const r = await api("/api/forge/ask", { method: "POST", body: { q } });
      wait.innerHTML = esc(r.reply);
      if (r.actions?.length) { const acts = document.createElement("div"); acts.className = "acts"; r.actions.forEach((a) => acts.appendChild(actionButton(a))); wait.appendChild(acts); }
      if (r.sources?.length) { const s = document.createElement("div"); s.className = "src"; s.textContent = t("console.read_more") + r.sources.join(" · "); wait.appendChild(s); }
    } catch (err) { wait.textContent = err.message; } };
  document.querySelectorAll(".quick [data-q]").forEach((b) => (b.onclick = () => { $("forge-q").value = b.dataset.q; $("forge-form").requestSubmit(); }));
  const forgeBtn = () => { const m = $("forge").classList.contains("min"); $("forge-toggle").textContent = m ? "+" : "–"; $("forge-toggle").setAttribute("aria-label", m ? t("console.open_the_helper") : t("console.hide_the_helper")); };
  $("forge-toggle").onclick = () => { $("forge").classList.toggle("min"); forgeBtn(); };
  async function forgeTips() { try { const r = await api("/api/forge/tips"); r.tips.forEach(showTip);
      const next = r.setup.find((s) => !s.done);
      forgeSay(next ? t("console.helper_next_step", { step: PLAIN_STEP[next.id] || next.label }) : t("console.helper_all_set")); } catch (e) {} }


  // ---------------------------------------------------------------- next step banner
  function goView(v) { const b = document.querySelector(`.nav [data-view="${v}"]`); if (b) b.click(); }
  function paintNext() {
    if (!status) return;
    const tt = $("next-title"), x = $("next-text"), b = $("next-btn");
    let title, text = "", btn = null, cls = "";
    const items = status.setup || [];
    const open = (id) => { const i = items.find((q) => q.id === id); return i && !i.done; };
    const total = Object.values(status.listeners || {}).reduce((a, c) => a + c.total, 0);
    const down = Object.entries(status.stages || {}).filter(([, ok]) => !ok).map(([n]) => STAGE[n] || n);
    if (!status.servers_ready) { title = t("console.the_box_is_starting_up"); text = t("console.please_wait_a_minute_or"); }
    else if (status.wizard_done === false) { title = t("console.finish_the_setup_guide"); text = t("console.it_takes_about_three_minutes"); btn = [t("console.start_the_setup_guide"), () => openWizard(false)]; }
    else if (status.live && down.length) { title = t("console.something_needs_attention"); text = `${down.join(" and ")} ${down.length > 1 ? "are" : "is"} not working. Tap Help for what to do.`; cls = "warn"; btn = [t("console.ask_for_help"), () => { $("forge").classList.remove("min"); forgeBtn(); $("forge-q").value = t("console.something_is_not_working"); $("forge-form").requestSubmit(); }]; }
    else if (status.live && total === 0) { title = t("console.you_are_live_nobody_has"); text = t("console.show_the_qr_codes_so_2"); btn = [t("console.show_the_qr_codes"), () => goView("share")]; }
    else if (status.live) { title = `You are live. ${total} ${total === 1 ? t("console.person_is") : t("console.people_are")} listening`; text = t("console.everything_looks_good_you_do"); cls = "good"; }
    else if (open("audio")) { title = t("console.check_the_microphone"); text = t("console.pick_the_microphone_and_make"); btn = [t("console.check_the_microphone"), () => goView("setup")]; }
    else if (open("langs")) { title = t("console.choose_your_listeners_languages"); text = t("console.tap_the_languages_people_in"); btn = [t("console.choose_languages"), () => goView("languages")]; }
    else if (open("wifi")) { title = t("console.wz_share_title"); text = t("console.show_the_qr_codes_so"); btn = [t("console.show_the_qr_codes"), () => goView("share")]; }
    else { title = t("console.you_are_ready"); text = t("console.when_the_service_begins_press_2"); cls = "good"; }
    tt.textContent = title; x.textContent = text; $("next").className = "next card " + cls;
    b.classList.toggle("hidden", !btn); if (btn) { b.textContent = btn[0]; b.onclick = btn[1]; }
  }

  // ---------------------------------------------------------------- preacher's language (any language can be preached)
  function fillSrcSelect(sel, d) {
    sel.innerHTML = `<option value="auto">${t("console.auto_detect_recommended")}</option>` + d.source_choices.map((x) =>
      `<option value="${x.code}">${esc(x.native)} · ${esc(x.name)}</option>`).join("");
    sel.value = d.source || "auto";
    const now = d.source_now ? (d.source_choices.find((x) => x.code === d.source_now) || {}).name : "";
    const note = $("src-now"); if (note && sel.id === "src-lang") note.textContent = now ? `Hearing now: ${now}${d.source === "auto" ? " (detected)" : ""}` : "";
    sel.onchange = async () => { try { await api("/api/settings", { method: "POST", body: { box: { source_language: sel.value } } }); } catch (e) { alert(friendly(e.message)); } refresh();
      // the operator's screen follows the preacher's language, unless the operator picked a screen language by hand
      const ui = PBI18N.normalize(sel.value, PBI18N.available);
      if (sel.value !== "auto" && ui && !uiLangChosenByHand) setUiLanguage(ui, true);
    };
  }

  // ---------------------------------------------------------------- first-run guide
  const WZ = { i: 0, tested: false, mode: "mic" };

  // ---------------------------------------------------------------- UI language (the operator's own language)
  let uiLangChosenByHand = false;
  const uiLangs = () => [
    ["en", "English", "English"], ["es", "Español", "Spanish"], ["pt-BR", t("console.portugu_s_brasil"), t("console.portuguese_brazil")],
    ["fr", "Français", "French"], ["fa", "فارسی", t("console.persian_farsi")], ["ar", "العربية", "Arabic"], ["ko", "한국어", "Korean"],
    ["zh-Hans", "简体中文", t("console.chinese_simplified")], ["ru", "Русский", "Russian"], ["sw", "Kiswahili", "Swahili"], ["hi", "हिन्दी", "Hindi"],
  ];
  const WZ_KEYS = [["ui.choose_language", "ui.choose_language_lead"], ["console.wz_name_title", "console.wz_name_lead"],
    ["console.wz_mic_title", "console.wz_mic_lead"], ["console.wz_test_title", "console.wz_test_lead"], ["console.wz_share_title", "console.wz_share_lead"]];
  function wzText(i, which) {
    const k = WZ_KEYS[i][which === "title" ? 0 : 1];
    const v = t(k);
    return v === k ? WZ_STEPS[i][which] : v;
  }
  function fillUiLangSelects() {
    for (const id of ["gate-ui-lang", "nav-ui-lang"]) {
      const sel = $(id); if (!sel) continue;
      sel.innerHTML = uiLangs().map(([c, nat]) => `<option value="${c}">${esc(nat)}</option>`).join("");
      sel.value = PBI18N.lang;
      sel.onchange = () => setUiLanguage(sel.value, false);
    }
  }
  async function setUiLanguage(code, fromPreacher) {
    if (!fromPreacher) uiLangChosenByHand = true;
    await PBI18N.init({ saved: code });
    PBI18N.lang = PBI18N.normalize(code, PBI18N.available) || "en";
    const d = await PBI18N.load(PBI18N.lang); PBI18N.dict = (d && d.strings) || {};
    PBI18N.apply();
    fillUiLangSelects();
    if (token) { try { await api("/api/settings", { method: "POST", body: { box: { ui_language: PBI18N.lang } } }); } catch (e) {} }
    document.querySelectorAll("#wz-uilang button").forEach((b) => b.classList.toggle("on", b.dataset.code === PBI18N.lang));
    if (!$("wizard").classList.contains("hidden")) renderWizard();
  }
  function wzStepUiLang() {
    $("wz-body").innerHTML = `<div id="wz-uilang" class="wz-uilang" role="group" aria-label="${esc(t("ui.language_label"))}">` +
      uiLangs().map(([c, nat, name]) => `<button type="button" data-code="${c}" lang="${c}" class="${c === PBI18N.lang ? "on" : ""}"><b>${esc(nat)}</b>${nat !== name ? `<span class="small">${esc(name)}</span>` : ""}</button>`).join("") +
      `</div>`;
    $("wz-uilang").querySelectorAll("button").forEach((b) => (b.onclick = () => setUiLanguage(b.dataset.code, false)));
  }
  const WZ_STEPS = [
    { title: t("ui.choose_language"), lead: t("ui.choose_language_lead") },
    { title: t("console.wz_name_title"), lead: t("console.wz_name_lead") },
    { title: t("console.wz_mic_title"), lead: t("console.wz_mic_lead") },
    { title: t("console.wz_test_title"), lead: t("console.wz_test_lead") },
    { title: t("console.wz_share_title"), lead: t("console.wz_share_lead") },
  ];
  async function openWizard(fresh) {
    WZ.i = 0; WZ.tested = false; $("wizard").classList.remove("hidden"); document.body.style.overflow = "hidden"; renderWizard();
  }
  async function closeWizard(done) {
    $("wizard").classList.add("hidden"); document.body.style.overflow = "";
    if (done) { try { await api("/api/settings", { method: "POST", body: { box: { wizard_done: true } } }); } catch (e) {} await refresh(); }
  }
  $("wz-skip").onclick = () => closeWizard(true);
  $("wizard-open").onclick = () => openWizard(false);
  $("wz-back").onclick = () => { if (WZ.i > 0) { WZ.i--; renderWizard(); } };
  $("wz-next").onclick = async () => {
    $("wz-err").textContent = ""; $("wz-next").disabled = true;
    try { const ok = await wizardLeave(WZ.i); if (!ok) return;
      if (WZ.i === WZ_STEPS.length - 1) { await closeWizard(true); goView("live"); forgeSay(t("console.you_are_all_set_when")); return; }
      WZ.i++; renderWizard();
    } catch (e) { $("wz-err").textContent = e.message; } finally { $("wz-next").disabled = false; }
  };
  function renderWizard() {
    const st = WZ_STEPS[WZ.i];
    $("wz-step").textContent = t("console.step_n_of_m", { n: WZ.i + 2, m: 6 }); $("wz-title").textContent = wzText(WZ.i, "title"); $("wz-lead").textContent = wzText(WZ.i, "lead"); $("wz-err").textContent = "";
    $("wz-dots").innerHTML = Array.from({ length: 6 }, (_, k) => `<i class="${k <= WZ.i + 1 ? "on" : ""}"></i>`).join("");
    $("wz-back").classList.toggle("hidden", WZ.i === 0);
    $("wz-next").textContent = WZ.i === WZ_STEPS.length - 1 ? t("console.finish") : t("console.next");
    [wzStepUiLang, wzStepName, wzStepMic, wzStepTest, wzStepShare][WZ.i]();
  }
  async function wzStepName() {
    const l = await api("/api/languages");
    const nm = status && status.box && status.box !== t("console.pentecost_box") ? status.box : "";
    $("wz-body").innerHTML = `<label for="wz-name">${t("console.wz_church_name")}</label>
      <input id="wz-name" value="${esc(nm)}" placeholder="${t("console.for_example_grace_community_church")}" maxlength="60" autocomplete="off">
      <p class="muted small">${t("console.wz_listeners_see_name")}</p>
      <label for="wz-src">${t("console.wz_preacher_language")}</label>
      <select id="wz-src" aria-label="${t("console.preacher_s_language")}"></select>
      <p class="muted small">${t("console.wz_auto_detect_note")}</p>
      <label>${t("console.wz_listener_languages")} <span class="muted small">${t("console.wz_tap_to_choose")}</span></label>
      <div id="wz-langs" class="chips big-chips"></div><p id="wz-lang-note" class="muted small"></p>`;
    const paint = (d) => {
      $("wz-langs").innerHTML = d.all.filter((x) => x.code !== d.source).map((x) =>
        `<button type="button" data-code="${x.code}" aria-pressed="${d.enabled.includes(x.code)}" class="${d.enabled.includes(x.code) ? "on" : ""}">${esc(x.native)} <span class="small">${esc(x.name)}${d.voices[x.code] ? " 🔊" : ""}</span></button>`).join("");
      $("wz-lang-note").textContent = t("console.wz_chosen_capacity", { n: d.enabled.length, max: d.max_live });
      $("wz-langs").querySelectorAll("button").forEach((b) => (b.onclick = async () => {
        const on = b.classList.contains("on"); $("wz-err").textContent = "";
        try { await api("/api/languages/" + b.dataset.code, { method: on ? "DELETE" : "POST" }); } catch (e) { $("wz-err").textContent = e.message; }
        paint(await api("/api/languages")); }));
    };
    paint(l);
    fillSrcSelect($("wz-src"), l);
  }
  async function wzStepMic() {
    const d = await api("/api/audio/devices").catch(() => ({ devices: [], current: "default" }));
    const cfg = (status && status.configured_source) || "";
    const sample = /^(file|file-fast):/.test(cfg);
    const opts = `<option value="default">${t("console.the_computer_s_usual")}</option>` + d.devices.filter((x) => x.inputs > 0).map((x) => `<option value="${x.index}" ${String(x.index) === String(d.current) ? "selected" : ""}>${esc(x.name)}</option>`).join("");
    $("wz-body").innerHTML = `<div class="wz-opts" role="radiogroup" aria-label="${t("console.where_the_sound_comes_from")}">
      <label class="wz-opt"><input type="radio" name="wzmode" value="mic" ${WZ.mode === "mic" ? "checked" : ""}><span><b>${t("console.this_computer")}</b><small>${t("console.wz_mic_plugged")}</small>
        <select id="wz-dev" aria-label="${t("console.microphone")}">${opts}</select></span></label>
      <label class="wz-opt"><input type="radio" name="wzmode" value="pulpit" ${WZ.mode === "pulpit" ? "checked" : ""}><span><b>${t("console.wz_phone_front")}</b><small>${esc(t("console.wz_open_phone_mic", { page: t("console.use_a_phone_as_the_2") }))}</small></span></label>
      ${sample ? `<label class="wz-opt"><input type="radio" name="wzmode" value="sample" ${WZ.mode === "sample" ? "checked" : ""}><span><b>${t("console.wz_practice_recording")}</b><small>${esc(srcLabel(cfg))}</small></span></label>` : ""}</div>`;
    document.querySelectorAll('input[name="wzmode"]').forEach((r) => (r.onchange = () => (WZ.mode = r.value)));
  }
  function wzStepTest() {
    $("wz-body").innerHTML = `<div class="wz-test"><button id="wz-test" class="primary big">Test the sound</button>
      <div class="meter" aria-hidden="true"><i id="wz-meter"></i></div>
      <p id="wz-test-res" class="wz-res" role="status">${WZ.mode === "pulpit" ? t("console.on_the_phone_open_the") : t("console.say_a_few_words_or")}</p></div>`;
    $("wz-test").onclick = async () => {
      $("wz-test-res").textContent = t("console.listening_for_3_seconds"); $("wz-test-res").className = "wz-res";
      try { const r = await api("/api/session/test", { method: "POST" }); WZ.tested = true;
        $("wz-test-res").textContent = r.ok ? verdictText(r.verdict) : t("console.the_test_did_not_work") + friendly(r.error || t("console.please_try_again"));
        $("wz-test-res").className = "wz-res " + (r.ok && r.verdict === "good" ? "good" : "warn");
      } catch (e) { $("wz-test-res").textContent = e.message; $("wz-test-res").className = "wz-res bad"; }
    };
  }
  // ---------------------------------------------------------------- voice matching (preacher's own voice; off by default)
  function vmBlock(prefix) {
    return `<details class="small vm-block"><summary>${esc(t("console.voice_match_title"))}</summary>
      <p class="muted small">${esc(t("console.voice_match_lead"))}</p>
      <div class="row"><input type="file" id="${prefix}-file" accept="audio/*,.wav,.m4a,.mp3,.ogg,.webm"><button type="button" id="${prefix}-upload">${esc(t("console.voice_match_upload"))}</button></div>
      <label class="check"><input type="checkbox" id="${prefix}-consent"> <span>${esc(t("console.voice_match_consent"))}</span></label>
      <label class="check"><input type="checkbox" id="${prefix}-on"> <span>${esc(t("console.voice_match_enable"))}</span></label>
      <p id="${prefix}-status" class="muted small"></p></details>`;
  }
  function vmStatusText(st) {
    if (!st) return "";
    const clip = st.has_clip ? t("console.voice_match_clip_saved", { s: st.seconds }) : t("console.voice_match_no_clip");
    return clip + " · " + (st.enabled ? t("console.voice_match_on") : t("console.voice_match_off"));
  }
  async function vmRefresh(prefix) {
    try {
      const st = await api("/api/voice-match");
      const s = $(prefix + "-status"); if (s) s.textContent = vmStatusText(st);
      const on = $(prefix + "-on"); if (on) on.checked = !!st.enabled;
      const c = $(prefix + "-consent"); if (c && st.consent) c.checked = true;
    } catch (e) { const s = $(prefix + "-status"); if (s) s.textContent = e.message; }
  }
  function vmWire(prefix) {
    const up = $(prefix + "-upload"); if (!up || up.dataset.wired) return; up.dataset.wired = "1";
    up.onclick = async () => {
      const f = $(prefix + "-file").files[0];
      if (!f) { $(prefix + "-status").textContent = t("console.voice_match_choose_file"); return; }
      try {
        const r = await fetch("/api/voice-match/clip", { method: "POST", headers: { authorization: "Bearer " + token, "content-type": "application/octet-stream" }, body: f });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.detail || r.statusText);
        await vmRefresh(prefix);
      } catch (e) { $(prefix + "-status").textContent = e.message; }
    };
    $(prefix + "-on").onchange = async (ev) => {
      try {
        await api("/api/voice-match", { method: "POST", body: { enabled: ev.target.checked, consent: $(prefix + "-consent").checked } });
      } catch (e) { ev.target.checked = !ev.target.checked; $(prefix + "-status").textContent = e.message; return; }
      await vmRefresh(prefix);
    };
    const del = $(prefix + "-delete");
    if (del) del.onclick = async () => { try { await api("/api/voice-match", { method: "POST", body: { delete: true } }); } catch (e) {} await vmRefresh(prefix); };
    vmRefresh(prefix);
  }

  function wzStepShare() {
    const bust = "?t=" + Date.now();
    $("wz-body").innerHTML = `<div class="qrs wz-qrs">
        <figure><img src="/api/qr/wifi.svg${bust}" alt="${t("console.code_to_join_the_wi")}"><figcaption>${t("console.1_join_the_wi_fi")}</figcaption></figure>
        <figure><img src="/api/qr/listen.svg${bust}" alt="${t("console.code_to_open_the_listening")}"><figcaption>${t("console.2_open_the_listening_page")}<br><b>${esc((status && status.url) || "")}</b></figcaption></figure></div>
      <details class="small"><summary>${t("console.wz_wifi_optional")}</summary>
        <div class="row"><input id="wz-ssid" placeholder="${t("console.wi_fi_name")}" aria-label="${t("console.wi_fi_name")}"><input id="wz-wpass" placeholder="${t("console.password_8_or_more_characters")}" aria-label="${t("console.wi_fi_password")}"></div></details>
      <div class="row"><button id="wz-ping">${t("console.wz_send_test")}</button><span id="wz-ping-res" class="muted small"></span></div>
      <p class="muted small">${t("console.wz_tip_print")}</p>` + vmBlock("wz-vm");
    vmWire("wz-vm");
    $("wz-ping").onclick = async () => { try { await api("/api/notice", { method: "POST", body: { text: t("console.hello_this_is_a_test") } });
      $("wz-ping-res").textContent = t("console.sent_phones_that_have_joined"); } catch (e) { $("wz-ping-res").textContent = e.message; } };
  }
  async function wizardLeave(i) {
    if (i === 1) {                                   // step 0 is the UI-language chooser (nothing to save here)
      const nm = ($("wz-name").value || "").trim();
      const l = await api("/api/languages");
      if (!l.enabled.length) throw new Error(t("console.choose_at_least_one_language"));
      if (nm) await api("/api/settings", { method: "POST", body: { box: { name: nm } } });
      return true;
    }
    if (i === 2) {
      if (WZ.mode === "mic") { await api("/api/settings", { method: "POST", body: { audio: { input: $("wz-dev").value, channel: -1 } } }); srcChoice = ""; }
      else if (WZ.mode === "pulpit") srcChoice = "pulpit"; else srcChoice = "";
      const r = document.querySelector(`input[name="src"][value="${srcChoice}"]`); if (r) r.checked = true;
      return true;
    }
    if (i === 3) { if (!WZ.tested && WZ.mode !== "pulpit") throw new Error(t("console.press_test_the_sound_first")); return true; }
    if (i === 4) {
      const ss = ($("wz-ssid")?.value || "").trim(), pw = ($("wz-wpass")?.value || "").trim();
      if (ss || pw) { if (pw && pw.length < 8) throw new Error(t("console.a_wi_fi_password_needs")); await api("/api/settings", { method: "POST", body: { net: { ssid: ss, wifi_password: pw } } }); }
      return true;
    }
    return true;
  }

  boot().catch((e) => { $("gate").classList.remove("hidden"); $("gate-err").textContent = e.message; });
  // voice-matching card on the Privacy screen (the wizard's share step wires its own copy)
  document.addEventListener("DOMContentLoaded", () => vmWire("vm"));
  if (document.readyState !== "loading") vmWire("vm");
})();
