// Prints the visible text pieces (between > and <) of a web page or script, one JSON object per line.
// Needs acorn (npm i acorn). Used by tests/test_i18n.py.
let acorn;
try { acorn = require("acorn"); } catch (e) { acorn = require("./vendor_acorn.js"); }
const fs = require("fs");
const file = process.argv[2];
const src = fs.readFileSync(file, "utf8");
const chunks = [];
if (file.endsWith(".html")) {
  const re = /<script[^>]*>([\s\S]*?)<\/script>/g; let m;
  let body = src.replace(re, (all, code) => { chunks.push(code); return ""; });
  body = body.replace(/<style[\s\S]*?<\/style>/g, "");
  chunks.push(body);
} else chunks.push(src);
const out = [];
function textOf(v) {
  const re = />([^<>]+)</g; let m;
  while ((m = re.exec(v))) { const t = m[1].trim(); if (/[A-Za-z]{2}/.test(t)) out.push(t); }
}
for (const c of chunks) {
  let ast;
  try { ast = acorn.parse(c, { ecmaVersion: "latest" }); } catch (e) {
    // html body: strip tags-with-i18n
    textOf(c); continue;
  }
  (function walk(n) {
    if (!n || typeof n.type !== "string") return;
    if (n.type === "Literal" && typeof n.value === "string") textOf(n.value);
    if (n.type === "TemplateLiteral") for (const q of n.quasis) textOf(q.value.cooked || "");
    for (const k of Object.keys(n)) { const x = n[k]; if (Array.isArray(x)) x.forEach(walk); else if (x && typeof x.type === "string") walk(x); }
  })(ast);
}
for (const t of out) console.log(JSON.stringify({ t }));
