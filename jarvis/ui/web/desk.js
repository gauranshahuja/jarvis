// The panel on the desktop: what the PC is made of and what it is doing.
export const DESK = location.search === "?desk";

const box = document.getElementById("system"), loads = Array(60).fill(0);
const size = n => { const i = n < 1e3 ? 0 : n < 1e6 ? 1 : n < 1e9 ? 2 : n < 1e12 ? 3 : 4, v = n / 1000 ** i; return (i && v < 10 ? v.toFixed(1) : Math.round(v)) + " " + ["B", "KB", "MB", "GB", "TB"][i]; };
const gib = n => (n / 2 ** 30).toFixed(n < 100 * 2 ** 30 ? 1 : 0);
const since = s => { const d = s / 86400 | 0, h = s / 3600 % 24 | 0, m = s / 60 % 60 | 0; return (d ? d + " d " : "") + (d || h ? h + " h " : "") + m + " min"; };

function el(tag, name, ...inside) { const e = document.createElement(tag); if (name) e.className = name; e.append(...inside); return e; }
const head = (name, value = "") => el("h2", "", name, el("b", "", value));
const row = (name, value) => el("div", "row", el("span", "", name), el("b", "", value));
function bar(share, hot = share > .9) {
  const i = el("i", hot ? "hot" : ""); i.style.width = Math.max(0, Math.min(1, share)) * 100 + "%"; return el("div", "bar", i);
}
function curve() {
  const c = document.createElement("canvas"), w = c.width = 592, h = c.height = 68, g = c.getContext("2d");
  const y = v => h - 2 - v / 100 * (h - 6);
  g.beginPath(); loads.forEach((v, i) => g.lineTo(i / (loads.length - 1) * w, y(v)));
  g.strokeStyle = "#e3bd84"; g.lineWidth = 2; g.stroke();
  g.lineTo(w, h); g.lineTo(0, h); g.fillStyle = "rgba(227,189,132,.10)"; g.fill();
  return c;
}
const extra = (...parts) => el("div", "extra", ...parts);

let last = 0;
export async function showSystem(state) {
  if (performance.now() - last < 2000) return;
  last = performance.now();
  let s; try { s = await (await fetch("/system", { cache: "no-store" })).json(); } catch { return; }
  const now = new Date(), a = s.about ?? { gpu: [] }; loads.push(s.cpu); loads.shift();
  const budget = state.budget ?? {};
  box.replaceChildren(
    el("div", "time", now.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }).replace(/\s*[ap]m$/i, "")),
    el("div", "date", now.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })),
    head(a.host ?? "This PC", a.windows), row("Running for", since(s.uptime)),
    ...a.gpu.map(g => row("Graphics", g)),
    head("Processor", Math.round(s.cpu) + "%"), row(a.cpu ?? "", ""), curve(),
    extra(...s.cores.map((c, i) => [c, i]).filter(([, i]) => i < 8).map(([c]) => bar(c / 100))),
    head("Memory", `${gib(s.memory.used)} of ${gib(s.memory.total)} GB`), bar(s.memory.used / s.memory.total),
    head("Storage"), ...s.disks.flatMap(d => [row(d.name, `${gib(d.used)} of ${gib(d.total)} GB`), bar(d.used / d.total)]),
    head("Network"), row("Down", size(s.network.down) + "/s"), row("Up", size(s.network.up) + "/s"),
    ...(s.battery == null ? [] : [head("Battery", `${Math.round(s.battery)}%${s.plugged ? ", charging" : ""}`), bar(s.battery / 100, s.battery < 20 && !s.plugged)]),
    extra(head("Busiest programs"), ...s.processes.map(p => row(p.name, `${Math.round(p.cpu)}%   ${size(p.memory)}`))),
    head("Claude this month", budget.spent == null ? "–" : `$${budget.spent.toFixed(2)} of $${budget.limit}`));
}
