// Pentecost Box pulpit microphone: this phone captures the preacher and streams 16 kHz mono PCM to the box.
// The sign-in token lives in sessionStorage (cleared when the tab closes) so a Safari tab reload does not log out mid-service.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const S = { token: null, ws: null, retry: 0, retryT: null, ctx: null, stream: null, node: null, on: false, muted: false,
    wake: null, status: null, lastStatus: 0, wasHidden: false };
  try { S.token = sessionStorage.getItem("pbox.pulpit"); } catch (e) {}
  const saveToken = (t) => { S.token = t; try { t ? sessionStorage.setItem("pbox.pulpit", t) : sessionStorage.removeItem("pbox.pulpit"); } catch (e) {} };
  const api = async (path, opts = {}) => {
    const r = await fetch(path, { ...opts, headers: { "content-type": "application/json", ...(S.token ? { authorization: "Bearer " + S.token } : {}) },
      body: opts.body ? JSON.stringify(opts.body) : undefined });
    const d = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
    if (r.status === 401) { saveToken(null); showGate(); }
    if (!r.ok) throw new Error(d.detail || d || r.statusText);
    return d;
  };

  function setState(text, cls) { $("state").className = "pill " + (cls || ""); $("state-text").textContent = text; }
  function banner(text) { $("banner").textContent = text || ""; $("banner").classList.toggle("hidden", !text); }

  async function boot() {
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      $("insecure").classList.remove("hidden");
      try { const s = await (await fetch("/api/public/setup", { cache: "no-store" })).json();
        if (s.pulpit_url) $("secure-link").href = s.pulpit_url.replace("127.0.0.1", location.hostname); } catch (e) {}
    }
    let st = null;
    try { st = await api("/api/auth/state"); } catch (e) { $("gate").classList.remove("hidden"); $("gate-err").textContent = e.message; return; }
    if (!st.initialized) { showGate(); $("gate-msg").textContent = "Set the admin PIN in the console first, then come back."; $("gate-go").disabled = true; return; }
    if (S.token && st.signed_in !== false) { try { await api("/api/status"); return enter(); } catch (e) {} }
    showGate();
  }
  function showGate() { $("panel").classList.add("hidden"); $("gate").classList.remove("hidden"); setState("Signed out"); setTimeout(() => $("pin").focus(), 50); }
  $("gate-go").onclick = async () => {
    $("gate-err").textContent = "";
    try { const r = await api("/api/auth/login", { method: "POST", body: { pin: $("pin").value } }); saveToken(r.token); $("pin").value = ""; enter(); }
    catch (e) { $("gate-err").textContent = e.message; }
  };
  $("pin").onkeydown = (e) => { if (e.key === "Enter") $("gate-go").click(); };

  function enter() { $("gate").classList.add("hidden"); $("panel").classList.remove("hidden"); connect(); }

  // ------------------------------------------------------------ WebSocket (survives drops; the session keeps running)
  function connect() {
    clearTimeout(S.retryT);
    if (S.ws) { S.ws.onclose = null; try { S.ws.close(); } catch (e) {} }
    setState(S.retry ? "Reconnecting…" : "Connecting…", S.retry ? "warn" : "");
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/pulpit?token=${encodeURIComponent(S.token || "")}`);
    ws.binaryType = "arraybuffer"; S.ws = ws;
    ws.onopen = () => { S.retry = 0; ws.send(JSON.stringify({ type: "hello", rate: 16000 })); if (S.muted) ws.send(JSON.stringify({ type: "mute", on: true })); paint(); banner(""); };
    ws.onmessage = (e) => { try { const m = JSON.parse(e.data); if (m.type === "status") { S.status = m; S.lastStatus = Date.now(); paint(); } } catch (err) {} };
    ws.onclose = (e) => {
      S.ws = null;
      if (e.code === 4401) { saveToken(null); showGate(); return; }
      if (e.code === 4403) { setState("Blocked", "bad"); banner("The box only allows the console on its own screen. Turn on \"console on the network\" in the console settings."); return; }
      setState("Reconnecting…", "warn"); if (S.retry > 1) banner("Lost the box. Reconnecting… (check the Wi-Fi)");
      S.retryT = setTimeout(connect, Math.min(5000, 300 * 2 ** S.retry++));
    };
  }
  setInterval(() => { if (S.ws && S.ws.readyState === 1 && (!S.on || Date.now() - S.lastStatus > 1500)) { try { S.ws.send(JSON.stringify({ type: "ping" })); } catch (e) {} } }, 1500);

  // ------------------------------------------------------------ microphone
  async function startMic() {
    if (!navigator.mediaDevices?.getUserMedia) { banner("This page needs the secure link (https) to use the microphone."); return; }
    try {
      S.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (e) { banner(e.name === "NotAllowedError" ? "Microphone permission was refused. Allow it in the browser settings, then tap Start." : "Could not open the microphone: " + e.message); return; }
    S.ctx = new (window.AudioContext || window.webkitAudioContext)();
    try { await S.ctx.resume(); } catch (e) {}
    const src = S.ctx.createMediaStreamSource(S.stream);
    const onChunk = (pcm, db) => { meter(db); if (S.ws && S.ws.readyState === 1 && S.ws.bufferedAmount < 64000) S.ws.send(pcm); };
    if (S.ctx.audioWorklet) {
      await S.ctx.audioWorklet.addModule("/static/pulpit/worklet.js");
      S.node = new AudioWorkletNode(S.ctx, "pb-capture");
      S.node.port.onmessage = (e) => onChunk(e.data.pcm, e.data.db);
    } else {                                       // old browsers: ScriptProcessor fallback
      const ratio = S.ctx.sampleRate / 16000; let pos = 0, acc = 0, cnt = 0, out = [], sum = 0;
      S.node = S.ctx.createScriptProcessor(4096, 1, 1);
      S.node.onaudioprocess = (ev) => { const ch = ev.inputBuffer.getChannelData(0);
        for (let i = 0; i < ch.length; i++) { acc += ch[i]; cnt++; pos++; if (pos >= ratio) { pos -= ratio; const v = Math.max(-1, Math.min(1, acc / cnt)); acc = 0; cnt = 0; sum += v * v; out.push(v < 0 ? v * 0x8000 : v * 0x7fff);
          if (out.length === 1600) { const rms = Math.sqrt(sum / 1600); onChunk(Int16Array.from(out).buffer, rms > 0 ? 20 * Math.log10(rms) : -120); out = []; sum = 0; } } } };
    }
    src.connect(S.node); if (!S.ctx.audioWorklet) S.node.connect(S.ctx.destination);
    S.stream.getAudioTracks().forEach((t) => (t.onended = () => { if (S.on) { stopMic(true); banner("The phone stopped the microphone (screen locked, a call, or another app). Tap Start to continue."); } }));
    S.on = true; requestWake(); paint();
    if (!(S.status && S.status.live)) {             // nothing running yet: start translation on this phone's input
      try { await api("/api/session/start", { method: "POST", body: { source: "pulpit" } }); } catch (e) { banner(e.message); }
    }
  }
  function stopMic(keepBanner) {
    S.on = false;
    try { S.node && S.node.disconnect(); } catch (e) {}
    try { S.stream && S.stream.getTracks().forEach((t) => t.stop()); } catch (e) {}
    try { S.ctx && S.ctx.close(); } catch (e) {}
    S.node = S.stream = S.ctx = null; releaseWake(); meter(null); if (!keepBanner) banner(""); paint();
  }
  function meter(db) {
    if (db === null) { $("bar").style.width = "0%"; $("db").textContent = "—"; return; }
    const pct = Math.max(0, Math.min(100, (db + 60) * (100 / 55)));
    $("bar").style.width = (S.muted ? 0 : pct) + "%"; $("db").textContent = S.muted ? "muted" : db <= -90 ? "silent" : db.toFixed(0) + " dB";
  }
  async function requestWake() { try { if ("wakeLock" in navigator && document.visibilityState === "visible") { S.wake = await navigator.wakeLock.request("screen"); S.wake.addEventListener("release", paint); } } catch (e) {} paint(); }
  function releaseWake() { try { S.wake && S.wake.release(); } catch (e) {} S.wake = null; }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") { if (S.on) S.wasHidden = true; return; }
    if (S.on) { requestWake(); if (S.ctx) S.ctx.resume().catch(() => {}); }
    if (S.wasHidden) { S.wasHidden = false; banner("You left this page. Check the level bar; if it is flat, tap Stop, then Start."); }
    if (!S.ws || S.ws.readyState > 1) { S.retry = 0; connect(); }
  });

  // ------------------------------------------------------------ paint
  function paint() {
    const st = S.status || {}, open = S.ws && S.ws.readyState === 1;
    const go = $("go"); go.setAttribute("aria-pressed", String(S.on)); go.classList.toggle("sending", S.on && open && !S.muted);
    go.querySelector("use").setAttribute("href", S.on ? "#i-stop" : "#i-mic"); $("go-text").textContent = S.on ? "Stop" : "Start";
    $("mute").disabled = !S.on; $("mute").setAttribute("aria-pressed", String(S.muted)); $("mute-text").textContent = S.muted ? "Unmute" : "Mute";
    if (!open) { /* state set by connect/onclose */ }
    else if (S.on && S.muted) setState("Muted", "warn");
    else if (S.on && st.using_pulpit) setState("On air", "live");
    else if (S.on) setState("Sending", "good");
    else setState("Connected", "good");
    $("f-live").textContent = st.live ? "Live" : "Not started";
    $("f-src").textContent = st.using_pulpit ? "This phone" : st.live ? "Another input" : "—";
    $("f-listeners").textContent = st.listeners ?? "—";
    $("f-wake").textContent = S.wake && !S.wake.released ? "Kept on" : "wakeLock" in navigator ? (S.on ? "Not held" : "—") : "Keep it on manually";
    $("switch").classList.toggle("hidden", !(st.live && !st.using_pulpit));
    $("end").classList.toggle("hidden", !st.live);
    $("hint").textContent = S.on && st.live && !st.using_pulpit ? "The box is translating another input. Tap \"Use this phone\" to switch." : "Speak normally. The bar should reach the gold part.";
  }
  $("go").onclick = () => (S.on ? stopMic() : startMic());
  $("mute").onclick = () => { S.muted = !S.muted; try { S.ws.send(JSON.stringify({ type: "mute", on: S.muted })); } catch (e) {} paint(); };
  $("switch").onclick = async () => { if (!confirm("Switch the box to this phone? Listeners hear a short pause.")) return;
    try { await api("/api/session/stop", { method: "POST" }); await api("/api/session/start", { method: "POST", body: { source: "pulpit" } }); } catch (e) { banner(e.message); } };
  $("end").onclick = async () => { if (!confirm("End translation for everyone?")) return; try { await api("/api/session/stop", { method: "POST" }); } catch (e) { banner(e.message); } stopMic(); };
  window.PB_PULPIT = S;
  boot();
})();
