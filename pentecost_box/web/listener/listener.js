// Pentecost Box listener. Plain JavaScript, nothing loaded from the internet.
// Privacy: this page stores NOTHING on the phone (no cookies, localStorage, sessionStorage or IndexedDB).
// Size, theme and language live only in memory and reset when the tab closes.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const T = {
    en: { jump: "Jump to live", pick: "Choose your language", hint: "Live translation of today's message. No app needed.", listen: "Listen", stop: "Stop audio",
      lock: "Keep playing when locked", live: "Live", waiting: "Waiting to start", ended: "Service ended", paused: "Paused",
      connecting: "Connecting…", reconnect: "Reconnecting…", lost: "Connection lost. Trying again…", empty: "Waiting for the message to begin…",
      stored: "Nothing is saved on this phone.", original: "Original", flagged: "Thanks, noted.", back: "Change language",
      unreach: "Cannot reach the box. Are you on its Wi-Fi?", lockOn: "Locked-screen audio is on (about 2 s extra delay)." },
    es: { jump: "Ir a lo último", pick: "Elija su idioma", hint: "Traducción en vivo del mensaje de hoy. No necesita app.", listen: "Escuchar", stop: "Detener audio",
      lock: "Seguir sonando con pantalla bloqueada", live: "En vivo", waiting: "Esperando inicio", ended: "Terminó el servicio", paused: "En pausa",
      connecting: "Conectando…", reconnect: "Reconectando…", lost: "Se perdió la conexión. Reintentando…", empty: "Esperando que comience el mensaje…",
      stored: "No se guarda nada en este teléfono.", original: "Original", flagged: "Gracias, anotado.", back: "Cambiar idioma",
      unreach: "No se encuentra la caja. ¿Está en su Wi-Fi?", lockOn: "Audio con pantalla bloqueada activado (unos 2 s más de retraso)." },
    "pt-BR": { pick: "Escolha seu idioma", hint: "Tradução ao vivo da mensagem de hoje.", listen: "Ouvir", stop: "Parar áudio",
      lock: "Continuar tocando com a tela bloqueada", live: "Ao vivo", waiting: "Aguardando início", ended: "Culto encerrado", paused: "Pausado",
      connecting: "Conectando…", reconnect: "Reconectando…", empty: "Aguardando o início da mensagem…", stored: "Nada é salvo neste telefone." },
    fr: { pick: "Choisissez votre langue", hint: "Traduction en direct du message.", listen: "Écouter", stop: "Arrêter l'audio",
      lock: "Continuer écran verrouillé", live: "En direct", waiting: "En attente", ended: "Culte terminé", paused: "En pause",
      connecting: "Connexion…", reconnect: "Reconnexion…", empty: "En attente du début du message…", stored: "Rien n'est enregistré sur ce téléphone." },
    ar: { pick: "اختر لغتك", hint: "ترجمة مباشرة لرسالة اليوم.", listen: "استمع", stop: "إيقاف الصوت", lock: "استمر عند قفل الشاشة",
      live: "مباشر", waiting: "في انتظار البدء", ended: "انتهت الخدمة", paused: "متوقف مؤقتًا", connecting: "جارٍ الاتصال…", reconnect: "إعادة الاتصال…",
      empty: "في انتظار بدء الرسالة…", stored: "لا يُحفظ شيء على هذا الهاتف." },
    fa: { pick: "زبان خود را انتخاب کنید", hint: "ترجمهٔ زندهٔ پیام امروز.", listen: "گوش دادن", stop: "توقف صدا", lock: "پخش با صفحهٔ قفل",
      live: "زنده", waiting: "در انتظار شروع", ended: "جلسه تمام شد", paused: "مکث", connecting: "در حال اتصال…", reconnect: "اتصال دوباره…",
      empty: "در انتظار شروع پیام…", stored: "هیچ چیزی روی این گوشی ذخیره نمی‌شود." },
    "zh-Hans": { pick: "请选择语言", hint: "今天信息的实时翻译。", listen: "收听", stop: "停止音频", lock: "锁屏后继续播放", live: "直播中",
      waiting: "等待开始", ended: "聚会已结束", paused: "已暂停", connecting: "正在连接…", reconnect: "正在重新连接…", empty: "等待信息开始…", stored: "本手机不保存任何内容。" },
    vi: { pick: "Chọn ngôn ngữ", hint: "Bản dịch trực tiếp sứ điệp hôm nay.", listen: "Nghe", stop: "Dừng âm thanh", lock: "Phát tiếp khi khóa màn hình",
      live: "Trực tiếp", waiting: "Đang chờ bắt đầu", ended: "Đã kết thúc", paused: "Tạm dừng", connecting: "Đang kết nối…", reconnect: "Đang kết nối lại…",
      empty: "Đang chờ sứ điệp bắt đầu…", stored: "Không lưu gì trên điện thoại này." },
  };
  const S = { info: null, lang: null, ws: null, retry: 0, audioOn: false, ctx: null, nextT: 0, pocket: false,
    size: 30, theme: "dark", wake: null, keepAwake: false, lastMsg: 0, state: "idle", retryTimer: null };
  const pickT = (code) => T[code] || T[(code || "").split("-")[0]] || null;
  const t = (k, code) => ((pickT(code || S.lang) || {})[k]) || T.en[k];
  const phoneLangs = () => (navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || "en"]).map((x) => x.toLowerCase());

  // ---------------------------------------------------------------- boot + picker
  async function boot() {
    const ui = phoneLangs()[0];
    $("pick-title").textContent = t("pick", ui); $("pick-hint").textContent = t("hint", ui); $("pick-note").textContent = t("stored", ui);
    try { S.info = await (await fetch("/api/public/info", { cache: "no-store" })).json(); }
    catch (e) { $("pick-hint").textContent = t("unreach", ui); setTimeout(boot, 3000); return; }
    const field = S.info.mode === "field";      // field branding: neutral name, no logos or credits
    document.querySelectorAll(".brandable").forEach((el) => el.classList.toggle("hidden", field));
    document.title = S.info.name || "Listen";
    $("boxname").textContent = S.info.name || "Pentecost Box";
    renderLangs();
  }

  function rank(code) {
    const c = code.toLowerCase(), base = c.split("-")[0], list = phoneLangs();
    for (let i = 0; i < list.length; i++) if (list[i] === c) return i * 2;
    for (let i = 0; i < list.length; i++) if (list[i].split("-")[0] === base) return i * 2 + 1;
    return 999;
  }

  function renderLangs() {
    const box = $("langs"); box.innerHTML = "";
    const sorted = S.info.languages.map((l, i) => ({ l, i, r: rank(l.code) })).sort((a, b) => a.r - b.r || a.i - b.i);
    sorted.forEach(({ l, r }, idx) => {
      const b = document.createElement("button");
      b.className = "lang" + (idx === 0 && r < 999 ? " first" : "");
      b.setAttribute("role", "listitem"); b.lang = l.code; b.dir = l.rtl ? "rtl" : "ltr";
      b.innerHTML = `<span class="names"><b></b><span></span></span>`;
      b.querySelector("b").textContent = l.native;
      b.querySelector(".names span").textContent = l.name;
      if (l.original) { const tag = document.createElement("em"); tag.className = "tag"; tag.textContent = t("original", l.code); b.appendChild(tag); }
      else if (l.audio) b.insertAdjacentHTML("beforeend", '<svg aria-label="audio"><use href="#i-speaker"/></svg>');
      b.onclick = () => choose(l.code);
      box.appendChild(b);
    });
  }

  function choose(code) {
    S.lang = code;
    const l = S.info.languages.find((x) => x.code === code) || {};
    document.documentElement.lang = code; document.documentElement.dir = l.rtl ? "rtl" : "ltr";
    $("langname").textContent = l.native || code;
    $("back").setAttribute("aria-label", t("back"));
    $("listen-text").textContent = t("listen"); $("lockplay-label").textContent = t("lock"); $("empty-text").textContent = t("empty"); $("jump").textContent = "↓ " + t("jump");
    $("listen").classList.toggle("hidden", !l.audio); $("lockplay-wrap").classList.toggle("hidden", !l.audio);
    $("pick").classList.add("hidden"); $("live").classList.remove("hidden");
    $("captions").innerHTML = ""; $("empty").classList.remove("hidden"); follow = true; $("jump").classList.add("hidden");
    window.scrollTo(0, 0);
    S.retry = 0; connect();
  }

  function leave() {
    stopAudio(); closeWs();
    document.documentElement.dir = "ltr"; S.lang = null;
    $("live").classList.add("hidden"); $("pick").classList.remove("hidden"); setBanner("");
  }

  // ---------------------------------------------------------------- connection
  function closeWs() { clearTimeout(S.retryTimer); if (S.ws) { S.ws.onclose = null; try { S.ws.close(); } catch (e) {} S.ws = null; } }

  function connect() {
    closeWs(); if (!S.lang) return;
    setState(S.retry ? "reconnect" : "connecting");
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/listen?lang=${encodeURIComponent(S.lang)}&audio=${S.audioOn && !S.pocket ? 1 : 0}`);
    ws.binaryType = "arraybuffer"; S.ws = ws;
    ws.onopen = () => { S.retry = 0; S.lastMsg = Date.now(); setBanner(""); };
    ws.onmessage = (e) => { S.lastMsg = Date.now(); typeof e.data === "string" ? onText(JSON.parse(e.data)) : onAudio(e.data); };
    ws.onclose = () => { S.ws = null; scheduleReconnect(); };
    ws.onerror = () => {};
  }

  function scheduleReconnect() {
    if (!S.lang) return;
    setState("reconnect"); if (S.retry >= 2) setBanner(t("lost"), "warn");
    const wait = Math.min(8000, 400 * 2 ** S.retry++) + Math.random() * 300;
    clearTimeout(S.retryTimer); S.retryTimer = setTimeout(connect, wait);
  }

  // heartbeat: phones silently drop sockets after sleep or Wi-Fi roaming; detect and recover
  setInterval(() => {
    if (!S.ws || S.ws.readyState !== 1) return;
    try { S.ws.send(JSON.stringify({ type: "ping", t: Date.now() })); } catch (e) {}
    if (Date.now() - S.lastMsg > 25000) { try { S.ws.close(); } catch (e) {} }
  }, 10000);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible" || !S.lang) return;
    if (!S.ws || S.ws.readyState > 1) { S.retry = 0; connect(); }
    if (S.audioOn || S.keepAwake) requestWake();
    if (S.ctx && S.audioOn) S.ctx.resume().catch(() => {});
  });
  window.addEventListener("online", () => { if (S.lang && (!S.ws || S.ws.readyState > 1)) { S.retry = 0; connect(); } });

  const STATE_CLS = { live: "live", connecting: "", reconnect: "warn", waiting: "", ended: "", paused: "warn" };
  function setState(k) {
    S.state = k;
    $("state").className = "pill " + (STATE_CLS[k] || "");
    $("state-text").textContent = t(k);
  }
  function serverState(st) { setState(st === "live" ? "live" : st === "paused" ? "paused" : st === "stopped" ? "ended" : "waiting"); }
  function setBanner(text, cls) { const b = $("banner"); b.textContent = text || ""; b.className = "banner " + (cls || "") + (text ? "" : " hidden"); }

  function onText(m) {
    if (m.type === "hello") { serverState(m.state); (m.recent || []).forEach((c) => addCaption(c, true)); showNotice(m.notice); }
    else if (m.type === "state") serverState(m.state);
    else if (m.type === "caption") addCaption(m);
    else if (m.type === "scripture") addScripture(m);
    else if (m.type === "notice") showNotice(m.text);
    else if (m.type === "speaking") pulse();
  }

  // ---------------------------------------------------------------- captions
  let pulseTimer = null;
  function pulse() { $("speaking").classList.remove("hidden"); clearTimeout(pulseTimer);
    pulseTimer = setTimeout(() => $("speaking").classList.add("hidden"), 1500); }
  function trim() { const c = $("captions"); while (c.children.length > 80) c.removeChild(c.firstChild); }
  // follow the newest line unless the reader scrolled up on purpose (touch/wheel/keys), then offer "jump to live"
  let follow = true, userAt = 0;
  function nearEnd() { return window.innerHeight + window.scrollY >= document.body.scrollHeight - 260; }
  ["touchmove", "wheel", "keydown"].forEach((e) => window.addEventListener(e, () => (userAt = Date.now()), { passive: true }));
  window.addEventListener("scroll", () => { if (Date.now() - userAt < 1200) { follow = nearEnd(); $("jump").classList.toggle("hidden", follow); } }, { passive: true });
  function scrollEnd() { if (follow) window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" }); }
  $("jump").onclick = () => { follow = true; $("jump").classList.add("hidden"); window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" }); };
  function shown() { $("empty").classList.add("hidden"); }

  function addCaption(m, replay) {
    if (!m || !m.text) return;
    const c = $("captions"); shown();
    // on reconnect the box replays its last few lines: skip the ones already on screen
    if (replay && [...c.querySelectorAll(".cap")].slice(-12).some((x) => x.textContent === m.text)) return;
    c.querySelectorAll(".cap.last").forEach((x) => x.classList.remove("last"));
    const p = document.createElement("p");
    p.className = "cap last" + ((m.flags || []).includes("unsure-hearing") ? " unsure" : "");
    p.textContent = m.text; p.dataset.sid = m.sid;
    p.ondblclick = () => flag(p);
    let timer; p.addEventListener("touchstart", () => (timer = setTimeout(() => flag(p), 700)), { passive: true });
    p.addEventListener("touchend", () => clearTimeout(timer)); p.addEventListener("touchmove", () => clearTimeout(timer), { passive: true });
    c.appendChild(p); trim(); scrollEnd(); $("speaking").classList.add("hidden");
  }

  function addScripture(m) {
    shown();
    const a = document.createElement("article"); a.className = "verse"; if (m.rtl) a.dir = "rtl";
    const ref = document.createElement("div"); ref.className = "ref";
    ref.textContent = m.label + (m.abbrev || m.bible ? " · " + (m.abbrev || m.bible) : ""); a.appendChild(ref);
    const p = document.createElement("p"); p.className = "txt";
    for (const v of m.verses || []) {
      const n = document.createElement("sup"); n.textContent = v.n; p.appendChild(n);
      p.appendChild(document.createTextNode(v.text + " "));
    }
    a.appendChild(p);
    a.insertAdjacentHTML("beforeend", '<div class="rule" aria-hidden="true"><i></i></div>');
    if (m.copyright) { const cp = document.createElement("div"); cp.className = "copy"; cp.textContent = m.copyright; a.appendChild(cp); }
    $("captions").appendChild(a); trim(); scrollEnd();
  }

  function showNotice(text) { const n = $("notice"); n.textContent = text || ""; n.classList.toggle("hidden", !text); }
  function flag(p) { if (p.classList.contains("flagged")) return; p.classList.add("flagged"); p.title = t("flagged");
    try { S.ws.send(JSON.stringify({ type: "flag", sid: Number(p.dataset.sid) })); } catch (e) {} }

  // ---------------------------------------------------------------- audio
  // Low-delay mode: mu-law 16 kHz frames over the WebSocket, played with Web Audio. Stops when the screen locks.
  // Locked-screen mode: a plain MP3 stream from the box (/audio/<lang>.mp3); keeps playing locked, ~2 s more delay.
  function mulaw(b) { const out = new Float32Array(b.length);
    for (let i = 0; i < b.length; i++) { const y = b[i] / 127.5 - 1; out[i] = Math.sign(y) * (Math.pow(256, Math.abs(y)) - 1) / 255; }
    return out; }

  function onAudio(buf) {
    if (!S.audioOn || !S.ctx || S.pocket) return;
    const u8 = new Uint8Array(buf); if (u8[0] !== 80 || u8[1] !== 66) return; // "PB"
    const rate = u8[6] | (u8[7] << 8);
    const pcm = mulaw(u8.subarray(16));
    const ab = S.ctx.createBuffer(1, pcm.length, rate); ab.copyToChannel(pcm, 0);
    const src = S.ctx.createBufferSource(); src.buffer = ab; src.connect(S.ctx.destination);
    const now = S.ctx.currentTime;
    if (S.nextT < now || S.nextT - now > 6) S.nextT = now + 0.05;    // fell far behind: jump to live
    src.start(S.nextT); S.nextT += ab.duration;
  }

  function sendAudioPref() { try { S.ws.send(JSON.stringify({ type: "set", audio: S.audioOn && !S.pocket })); } catch (e) {} }

  async function startAudio() {
    S.audioOn = true;
    if (S.pocket) startPocket();
    else {
      S.ctx = S.ctx || new (window.AudioContext || window.webkitAudioContext)();
      try { await S.ctx.resume(); } catch (e) {}
      const b = S.ctx.createBuffer(1, 1, 22050), s = S.ctx.createBufferSource(); s.buffer = b; s.connect(S.ctx.destination); s.start(0); // iOS unlock
      S.nextT = 0;
    }
    requestWake(); mediaSession(); sendAudioPref(); paintListen();
  }
  function stopAudio() {
    S.audioOn = false; stopPocket();
    if (S.ctx) S.ctx.suspend().catch(() => {});
    if (!S.keepAwake) releaseWake();
    if ("mediaSession" in navigator) navigator.mediaSession.playbackState = "paused";
    sendAudioPref(); paintListen();
  }
  function paintListen() {
    const b = $("listen"); b.setAttribute("aria-pressed", String(S.audioOn));
    $("listen-text").textContent = S.audioOn ? t("stop") : t("listen");
    b.querySelector("use").setAttribute("href", S.audioOn ? "#i-stop" : "#i-speaker");
  }
  function startPocket() { const a = $("pocket"); a.src = `/audio/${encodeURIComponent(S.lang)}.mp3?t=${Date.now()}`; a.play().catch(() => {}); }
  function stopPocket() { const a = $("pocket"); a.pause(); a.removeAttribute("src"); a.load(); }
  $("pocket").addEventListener("error", () => { if (S.audioOn && S.pocket) setTimeout(startPocket, 2000); });   // stream dropped: retry
  $("pocket").addEventListener("ended", () => { if (S.audioOn && S.pocket) setTimeout(startPocket, 1000); });

  function mediaSession() {
    if (!("mediaSession" in navigator)) return;
    const l = S.info.languages.find((x) => x.code === S.lang) || {};
    try {
      navigator.mediaSession.metadata = new MediaMetadata({ title: `${l.native || S.lang} · ${t("live")}`, artist: S.info.name || "",
        artwork: [{ src: "/static/common/mark.svg", sizes: "any", type: "image/svg+xml" }] });
      navigator.mediaSession.playbackState = "playing";
      navigator.mediaSession.setActionHandler("play", () => startAudio());
      navigator.mediaSession.setActionHandler("pause", () => stopAudio());
      navigator.mediaSession.setActionHandler("stop", () => stopAudio());
    } catch (e) {}
  }

  // Wake Lock keeps the screen on (Safari 16.4+, Chrome 84+). Browsers drop it when the tab hides; we re-request on return.
  async function requestWake() { try { if ("wakeLock" in navigator && document.visibilityState === "visible") S.wake = await navigator.wakeLock.request("screen"); } catch (e) {} }
  function releaseWake() { try { S.wake && S.wake.release(); } catch (e) {} S.wake = null; }

  // ---------------------------------------------------------------- display
  function setSize(px) { S.size = Math.max(20, Math.min(60, Number(px))); document.documentElement.style.setProperty("--cap-size", S.size + "px");
    $("size").value = S.size; $("size-val").textContent = S.size + " px"; }
  function setTheme(th) { S.theme = th; document.documentElement.dataset.theme = th;
    document.querySelectorAll(".seg [data-theme]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.theme === th)));
    document.querySelector('meta[name="theme-color"]').content = th === "light" ? "#fbf7ef" : th === "contrast" ? "#000000" : "#0c1220"; }

  $("listen").onclick = () => (S.audioOn ? stopAudio() : startAudio());
  $("lockplay").onchange = (e) => { const was = S.audioOn; if (was) stopAudio(); S.pocket = e.target.checked;
    setBanner(S.pocket ? t("lockOn") : ""); if (S.pocket) setTimeout(() => setBanner(""), 5000); if (was) startAudio(); };
  $("back").onclick = leave;
  $("smaller").onclick = () => setSize(S.size - 4);
  $("bigger").onclick = () => setSize(S.size + 4);
  $("settings-btn").onclick = () => $("settings").showModal();
  $("close-settings").onclick = () => $("settings").close();
  $("settings").addEventListener("click", (e) => { if (e.target === $("settings")) $("settings").close(); });
  $("size").oninput = (e) => setSize(e.target.value);
  $("keepawake").onchange = (e) => { S.keepAwake = e.target.checked; S.keepAwake ? requestWake() : (S.audioOn || releaseWake()); };
  document.querySelectorAll(".seg [data-theme]").forEach((b) => (b.onclick = () => setTheme(b.dataset.theme)));
  setSize(window.innerWidth >= 900 ? 34 : 30);
  window.PB_LISTENER = S;   // for tests
  boot();
})();
