(() => {
  if (window.__tutCursor) return; window.__tutCursor = true;
  const mk = () => {
    if (!document.body || document.getElementById("__tut_cursor")) return;
    const c = document.createElement("div");
    c.id = "__tut_cursor";
    c.style.cssText = "position:fixed;left:0;top:0;width:26px;height:26px;margin:-13px 0 0 -13px;border-radius:50%;" +
      "background:rgba(242,181,68,.45);border:3px solid #f2b544;box-shadow:0 0 0 2px rgba(0,0,0,.35);pointer-events:none;" +
      "z-index:2147483647;transform:translate(-100px,-100px);transition:transform .05s linear,width .1s,height .1s";
    document.body.appendChild(c);
  };
  document.addEventListener("DOMContentLoaded", mk);
  const move = (e) => { mk(); const c = document.getElementById("__tut_cursor"); if (c) c.style.transform = `translate(${e.clientX}px,${e.clientY}px)`; };
  window.addEventListener("mousemove", move, true);
  window.addEventListener("mousedown", (e) => {
    mk(); const r = document.createElement("div");
    r.style.cssText = `position:fixed;left:${e.clientX - 22}px;top:${e.clientY - 22}px;width:44px;height:44px;border-radius:50%;` +
      "border:4px solid #e4572e;pointer-events:none;z-index:2147483646;opacity:.9;transition:transform .45s ease-out,opacity .45s ease-out";
    document.body.appendChild(r);
    requestAnimationFrame(() => { r.style.transform = "scale(1.8)"; r.style.opacity = "0"; });
    setTimeout(() => r.remove(), 500);
  }, true);
  window.addEventListener("touchstart", (e) => {
    const t = e.touches[0]; if (!t) return;
    mk(); const r = document.createElement("div");
    r.style.cssText = `position:fixed;left:${t.clientX - 26}px;top:${t.clientY - 26}px;width:52px;height:52px;border-radius:50%;` +
      "background:rgba(242,181,68,.35);border:4px solid #f2b544;pointer-events:none;z-index:2147483646;transition:transform .5s ease-out,opacity .5s ease-out";
    document.body.appendChild(r);
    requestAnimationFrame(() => { r.style.transform = "scale(1.6)"; r.style.opacity = "0"; });
    setTimeout(() => r.remove(), 550);
  }, true);
})();
(() => {
  if (window.__wsHook) return; window.__wsHook = true;
  const W = window.WebSocket; window.__ws = [];
  const P = function (...a) { const w = new W(...a); window.__ws.push(w); return w; };
  P.prototype = W.prototype;
  for (const k of ["CONNECTING", "OPEN", "CLOSING", "CLOSED"]) P[k] = W[k];
  window.WebSocket = P;
})();
