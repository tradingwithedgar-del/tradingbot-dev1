/* The trading desk as a little office: each agent is a character at its own desk, acting out every task from the
   journal - live, or replaying a day at speed. Debates happen at the meeting table, briefs go on the whiteboard,
   results on the scoreboard. All art is drawn here in code. */
(function () {
"use strict";
const TW = 64, TH = 32, ZH = 34, W = 18, D = 21, FLOOR = 13, WALL = 3.3, WALK = 2.6;   // y < FLOOR: trading floor
const iso = (x, y, z = 0) => [(x - y) * TW / 2, (x + y) * TH / 2 - z * ZH];
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function rgbOf(c) {
  c = String(c || "#888888").trim();
  if (c.startsWith("rgb")) return c.match(/[\d.]+/g).slice(0, 3).map(Number);
  if (c.length === 4) c = "#" + [...c.slice(1)].map(x => x + x).join("");
  const n = parseInt(c.slice(1), 16);
  return [n >> 16, (n >> 8) & 255, n & 255];
}
function shade(c, f) {
  const [r, g, b] = rgbOf(c), t = f < 0 ? 0 : 255, p = Math.abs(f);
  return `rgb(${Math.round(r + (t - r) * p)},${Math.round(g + (t - g) * p)},${Math.round(b + (t - b) * p)})`;
}
const rgba = (c, a) => { const [r, g, b] = rgbOf(c); return `rgba(${r},${g},${b},${a})`; };

// ---- drawing primitives -------------------------------------------------------------------------------
function poly(ctx, pts, fill, stroke) {
  ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
  ctx.closePath();
  if (fill) { ctx.fillStyle = fill; ctx.fill(); }
  if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 0.8; ctx.stroke(); }
}
function box(ctx, x, y, z, w, d, h, c, edge = "rgba(0,0,0,.10)") {
  poly(ctx, [iso(x, y + d, z), iso(x + w, y + d, z), iso(x + w, y + d, z + h), iso(x, y + d, z + h)], shade(c, -0.05), edge);
  poly(ctx, [iso(x + w, y, z), iso(x + w, y + d, z), iso(x + w, y + d, z + h), iso(x + w, y, z + h)], shade(c, -0.2), edge);
  poly(ctx, [iso(x, y, z + h), iso(x + w, y, z + h), iso(x + w, y + d, z + h), iso(x, y + d, z + h)], shade(c, 0.1), edge);
}
const flat = (ctx, x, y, w, d, c, z = 0.004) =>
  poly(ctx, [iso(x, y, z), iso(x + w, y, z), iso(x + w, y + d, z), iso(x, y + d, z)], c);
function circle(ctx, x, y, r, fill) { ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fillStyle = fill; ctx.fill(); }
function ellipse(ctx, x, y, rx, ry, fill, stroke, lw = 2) {
  ctx.beginPath(); ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
  if (fill) { ctx.fillStyle = fill; ctx.fill(); }
  if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw; ctx.stroke(); }
}
function rrect(ctx, x, y, w, h, r, fill) {
  ctx.beginPath(); ctx.roundRect ? ctx.roundRect(x, y, w, h, r) : ctx.rect(x, y, w, h);
  ctx.fillStyle = fill; ctx.fill();
}
// Draw in a wall's own plane. Local px: x to the right along the wall, y down. fn(width, height)
function onBackWall(ctx, x0, x1, z0, z1, fn) {
  const [ox, oy] = iso(x0, 0, z1); ctx.save(); ctx.transform(1, TH / TW, 0, 1, ox, oy);
  fn((x1 - x0) * TW / 2, (z1 - z0) * ZH); ctx.restore();
}
function onLeftWall(ctx, y0, y1, z0, z1, fn) {
  const [ox, oy] = iso(0, y1, z1); ctx.save(); ctx.transform(1, -TH / TW, 0, 1, ox, oy);
  fn((y1 - y0) * TW / 2, (z1 - z0) * ZH); ctx.restore();
}
function wrap(ctx, text, maxW, maxLines) {
  const words = String(text || "").split(/\s+/).filter(Boolean), lines = [];
  let cur = "", cut = false;
  for (let i = 0; i < words.length; i++) {
    const t = cur ? cur + " " + words[i] : words[i];
    if (ctx.measureText(t).width > maxW && cur) {
      lines.push(cur); cur = words[i];
      if (lines.length === maxLines) { cut = true; cur = ""; break; }
    } else cur = t;
  }
  if (cur) lines.push(cur);
  if (cut) {
    let last = lines[maxLines - 1];
    while (last.length > 1 && ctx.measureText(last + "…").width > maxW) last = last.slice(0, -1);
    lines[maxLines - 1] = last + "…";
  }
  return lines;
}
const short = (s, n) => { s = String(s || "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s; };

// ---- the office layout ----------------------------------------------------------------------------------
const DESKS = {
  research: {x: 2, y: 3}, news: {x: 5, y: 3}, judge: {x: 8, y: 3, w: 3},
  technical: {x: 2, y: 7}, bull: {x: 5, y: 7}, bear: {x: 8, y: 7},
  risk: {x: 2, y: 11}, executor: {x: 5, y: 11}, scorekeeper: {x: 8, y: 11},
};
const HOME = {lab: {x: 16, y: 9.45, fx: 0, fy: 1, sit: true, label: "At the lab bench"}};
for (const [id, d] of Object.entries(DESKS)) HOME[id] = {x: d.x + (d.w || 2) / 2, y: d.y - 0.5, fx: 0, fy: 1, sit: true, label: "At the desk"};
const MEET = {
  judge: [13.5, 5.5, 0, 1], research: [12.5, 5.5, 0, 1], news: [14.5, 5.5, 0, 1], bull: [11.4, 7, 1, 0],
  bear: [15.6, 7, -1, 0], technical: [12.5, 8.5, 0, -1], executor: [13.5, 8.5, 0, -1], risk: [14.5, 8.5, 0, -1],
};
const SPOTS = {
  whiteboard: {x: 11.5, y: 0.95, fx: 0, fy: -1, label: "Writing on the whiteboard"},
  scoreboard: {x: 0.95, y: 3.3, fx: -1, fy: 0, label: "Updating the scoreboard"},
  coffee: {x: 16.6, y: 1.5, fx: 0, fy: -1, label: "Getting coffee"},
  cooler: {x: 1.3, y: 12.35, fx: -1, fy: 0, label: "At the water cooler"},
  window: {x: 6, y: 0.95, fx: 0, fy: -1, label: "Watching the market screens"},
  window2: {x: 2.4, y: 0.95, fx: 0, fy: -1, label: "Watching the big market screen"},
  sofa: {x: 0.78, y: 8.6, fx: 1, fy: 0, sit: true, label: "Taking a break on the sofa"},
  sofa2: {x: 0.78, y: 7.7, fx: 1, fy: 0, sit: true, label: "Taking a break on the sofa"},
  plant: {x: 16.4, y: 4.3, fx: 1, fy: 0, label: "Watering the plant"},
};
for (const [id, [x, y, fx, fy]] of Object.entries(MEET)) SPOTS["meet:" + id] = {x, y, fx, fy, sit: true, label: "At the meeting table"};
const IDLE = ["coffee", "coffee", "coffee", "cooler", "window", "window2", "sofa", "sofa2", "plant"];

// ---- the Learning Center (a library) and the Lounge, behind a low wall at y = FLOOR ------------------------
const CAMPUS_ORDER = ["research", "news", "technical", "bull", "bear", "judge", "risk", "executor", "scorekeeper", "lab"];
const LIB = {};
CAMPUS_ORDER.forEach((id, i) => { LIB[id] = {x: 2.5 + (i % 5), y: i < 5 ? 14.85 : 17.85, fx: 0, fy: 1, sit: true, label: "Studying in the Learning Center"}; });
SPOTS.lectern = {x: 1.05, y: 16.4, fx: 1, fy: 0, label: "Teaching at the Learning Center board"};
const LOUNGE = {
  sofaA: [10.5, 13.95, 0, 1, true], sofaB: [11.5, 13.95, 0, 1, true], sofaC: [12.5, 13.95, 0, 1, true],
  bean1: [15.3, 15.0, 0, 1, true], bean2: [16.6, 15.0, 0, 1, true],
  chess1: [14.15, 17.6, 1, 0, true], chess2: [15.85, 17.6, -1, 0, true],
  pong1: [10.35, 19.0, 1, 0, false], pong2: [13.65, 19.0, -1, 0, false],
  guitar: [17.05, 17.4, -1, 0, true], easel: [14.9, 20.45, 0, -1, false], arcade: [17.1, 20.45, 0, -1, false],
};
for (const [k, [x, y, fx, fy, sit]] of Object.entries(LOUNGE)) SPOTS["lounge:" + k] = {x, y, fx, fy, sit, label: "On a break in the lounge"};
const LOUNGE_ACTS = [            // what an agent says it's doing on its break -> where it goes in the lounge
  [/chess|board game|puzzle|sudoku|crossword/i, ["chess1", "chess2"]],
  [/guitar|music|jazz|song|piano|melod|vinyl|playlist|chord/i, ["guitar"]],
  [/video game|arcade|gaming|retro game|racing game/i, ["arcade"]],
  [/ping|table tennis/i, ["pong1", "pong2"]],
  [/paint|draw|sketch|doodl|\bart\b|watercolou?r/i, ["easel"]],
];
const LOUNGE_ANY = ["sofaA", "sofaB", "sofaC", "bean1", "bean2", "chess1", "guitar", "easel", "arcade", "pong1", "chess2", "pong2"];

const LOOKS = {
  research: {skin: "#f1c7a3", hair: "#3b2a20", style: "bob", acc: "glasses"},
  news: {skin: "#8d5a3b", hair: "#1d1b1a", style: "curly", acc: "headset"},
  technical: {skin: "#e3b08a", hair: "#6b4423", style: "short", acc: "glasses"},
  bull: {skin: "#c68a5c", hair: "#2a1d14", style: "spiky"},
  bear: {skin: "#f3d2b8", hair: "#a3502b", style: "long"},
  judge: {skin: "#d9a27a", hair: "#9a9a9a", style: "slick", suit: "#2a2f3a", acc: "tie"},
  risk: {skin: "#a86b48", hair: "#141414", style: "bun"},
  executor: {skin: "#f0c09a", hair: "#d9ad45", style: "messy", acc: "headset"},
  scorekeeper: {skin: "#7a4a30", hair: "#0f0f0f", style: "bald", acc: "visor"},
  lab: {skin: "#e8b896", hair: "#5a5a5a", style: "messy", coat: true, acc: "glasses"},
};

// ---- walkable grid + paths --------------------------------------------------------------------------------
const blocked = Array.from({length: W}, () => new Array(D).fill(false));
function mark(x, y, w, d) {
  for (let i = Math.floor(x); i <= Math.ceil(x + w) - 1; i++)
    for (let j = Math.floor(y); j <= Math.ceil(y + d) - 1; j++) if (i >= 0 && j >= 0 && i < W && j < D) blocked[i][j] = true;
}
const free = (i, j) => i >= 0 && j >= 0 && i < W && j < D && !blocked[i][j];
function nearestFree(i, j) {
  i = clamp(i, 0, W - 1); j = clamp(j, 0, D - 1);
  if (free(i, j)) return [i, j];
  for (let r = 1; r < 6; r++) for (let a = -r; a <= r; a++) for (const [p, q] of [[i + a, j - r], [i + a, j + r], [i - r, j + a], [i + r, j + a]])
    if (free(p, q)) return [p, q];
  return [i, j];
}
function findPath(sx, sy, tx, ty) {
  const [si, sj] = nearestFree(Math.floor(sx), Math.floor(sy)), [gi, gj] = nearestFree(Math.floor(tx), Math.floor(ty));
  const key = (i, j) => i * 100 + j, open = [[si, sj]], came = new Map(), g = new Map([[key(si, sj), 0]]);
  const h = (i, j) => Math.hypot(i - gi, j - gj);
  const f = new Map([[key(si, sj), h(si, sj)]]);
  while (open.length) {
    open.sort((a, b) => f.get(key(...a)) - f.get(key(...b)));
    const [ci, cj] = open.shift();
    if (ci === gi && cj === gj) break;
    for (let di = -1; di <= 1; di++) for (let dj = -1; dj <= 1; dj++) {
      if (!di && !dj) continue;
      const ni = ci + di, nj = cj + dj;
      if (!free(ni, nj) || (di && dj && (!free(ci + di, cj) || !free(ci, cj + dj)))) continue;
      const ng = g.get(key(ci, cj)) + (di && dj ? 1.414 : 1), k = key(ni, nj);
      if (ng < (g.has(k) ? g.get(k) : Infinity)) {
        came.set(k, [ci, cj]); g.set(k, ng); f.set(k, ng + h(ni, nj));
        if (!open.some(([a, b]) => a === ni && b === nj)) open.push([ni, nj]);
      }
    }
  }
  const path = [];
  let cur = [gi, gj];
  if (!came.has(key(gi, gj)) && !(gi === si && gj === sj)) return [[tx, ty]];
  while (cur && !(cur[0] === si && cur[1] === sj)) { path.unshift([cur[0] + 0.5, cur[1] + 0.5]); cur = came.get(key(...cur)); }
  path.push([tx, ty]);
  // skip the first tile centre if we're already past it
  if (path.length > 1 && Math.hypot(path[0][0] - sx, path[0][1] - sy) < 0.7) path.shift();
  return path;
}

// ---- furniture -------------------------------------------------------------------------------------------
const ITEMS = [];
function add(x, y, w, d, draw, {block = true, key = null} = {}) {
  ITEMS.push({key: key ?? (x + w / 2 + y + d / 2), draw});
  if (block) mark(x, y, w, d);
}
const WOOD = "#b98b5e", TOP = "#dcb98f", DARK = "#2b2e35", CHAIR = "#3d4350";

function chair(sx, sy, fx, fy, back = true) {
  add(sx - 0.25, sy - 0.25, 0.5, 0.5, ctx => {
    box(ctx, sx - 0.04, sy - 0.04, 0, 0.08, 0.08, 0.36, "#6b7080");
    box(ctx, sx - 0.25, sy - 0.25, 0.36, 0.5, 0.5, 0.07, CHAIR);
  }, {block: false, key: sx + sy - 0.15});
  if (!back) return;
  const bx = sx - fx * 0.27, by = sy - fy * 0.27, w = fy ? 0.5 : 0.08, d = fy ? 0.08 : 0.5;
  add(bx - w / 2, by - d / 2, w, d, ctx => box(ctx, bx - w / 2, by - d / 2, 0.43, w, d, 0.52, CHAIR), {block: false, key: bx + by});
}
function desk(id, sim) {
  const {x, y} = DESKS[id], w = DESKS[id].w || 2;
  add(x, y, w, 1, ctx => {
    box(ctx, x, y, 0, 0.1, 1, 0.66, WOOD); box(ctx, x + w - 0.1, y, 0, 0.1, 1, 0.66, WOOD);
    box(ctx, x + 0.1, y + 0.86, 0.18, w - 0.2, 0.06, 0.48, shade(WOOD, -0.08));
    box(ctx, x, y, 0.66, w, 1, 0.07, id === "judge" ? "#8a5a3c" : TOP);
    const a = sim.agents[id], on = a && a.target === HOME[id] && a.arrived() && a.busyGlow();
    const mons = w > 2 ? [x + w / 2 - 1.0, x + w / 2 + 0.15] : [x + w / 2 - 0.42];
    for (const mx of mons) {
      box(ctx, mx + 0.37, y + 0.58, 0.73, 0.1, 0.1, 0.08, DARK);
      box(ctx, mx, y + 0.55, 0.8, 0.85, 0.08, 0.3, DARK);
      if (on) {
        const [gx, gy] = iso(mx + 0.42, y + 0.55, 1.12);
        ellipse(ctx, gx, gy, 18, 6, rgba(sim.color(id), 0.28));
        poly(ctx, [iso(mx, y + 0.55, 1.1), iso(mx + 0.85, y + 0.55, 1.1), iso(mx + 0.85, y + 0.55, 1.13), iso(mx, y + 0.55, 1.13)], sim.color(id));
      }
    }
    box(ctx, x + 0.18, y + 0.3, 0.73, 0.13, 0.13, 0.13, sim.color(id));                     // mug
    box(ctx, x + w - 0.55, y + 0.2, 0.73, 0.35, 0.45, 0.04, "#f4f1ea");                    // papers
  });
  chair(HOME[id].x, HOME[id].y, 0, 1);
}
function plant(x, y, big = false) {
  add(x, y, 0.5, 0.5, ctx => {
    box(ctx, x, y, 0, 0.5, 0.5, 0.38, "#b9653f");
    const [cx, cy] = iso(x + 0.25, y + 0.25, 0.38);
    const s = big ? 1.35 : 1;
    for (const [dx, dy, r, c] of [[-7, -10, 8, "#3f7d4a"], [6, -12, 8, "#4b8f55"], [0, -20, 9, "#57a061"], [-4, -28, 6, "#4b8f55"], [5, -27, 6, "#3f7d4a"]])
      circle(ctx, cx + dx * s, cy + dy * s, r * s, c);
  });
}
function buildOffice(sim) {
  for (const id of Object.keys(DESKS)) desk(id, sim);
  // meeting table
  add(12, 6, 3, 2, ctx => {
    for (const [lx, ly] of [[12.2, 6.2], [14.7, 6.2], [12.2, 7.7], [14.7, 7.7]]) box(ctx, lx, ly, 0, 0.1, 0.1, 0.6, "#7a7f88");
    box(ctx, 12, 6, 0.6, 3, 2, 0.08, "#efe9dc");
    box(ctx, 12.6, 6.6, 0.68, 0.5, 0.35, 0.03, "#f8f6f0"); box(ctx, 14.0, 7.0, 0.68, 0.45, 0.3, 0.03, "#f8f6f0");
    box(ctx, 13.2, 6.8, 0.68, 0.55, 0.4, 0.03, "#3a3d44");
  });
  for (const [x, y, fx, fy] of Object.values(MEET)) chair(x, y, fx, fy);
  // lab corner: bench, stool, server rack
  add(15, 10, 2, 1, ctx => {
    box(ctx, 15, 10, 0, 2, 1, 0.85, "#e8ecef");
    box(ctx, 15.2, 10.4, 0.85, 0.16, 0.16, 0.3, "#62c3d9"); box(ctx, 15.5, 10.55, 0.85, 0.14, 0.14, 0.22, "#e8a33d");
    box(ctx, 15.8, 10.35, 0.85, 0.12, 0.12, 0.36, "#8fd17b");
    box(ctx, 16.25, 10.5, 0.85, 0.6, 0.08, 0.32, DARK);
  });
  chair(HOME.lab.x, HOME.lab.y, 0, 1, false);
  add(13.6, 0.15, 0.75, 0.8, ctx => {           // server rack against the back wall
    box(ctx, 13.6, 0.15, 0, 0.75, 0.8, 1.95, "#23262c");
    const t = performance.now();
    for (let r = 0; r < 7; r++) for (let c = 0; c < 3; c++) {
      const on = Math.sin(t / 300 + r * 1.7 + c * 2.3) > 0.2;
      const p = iso(13.75 + c * 0.2, 0.95, 0.25 + r * 0.24);
      ctx.fillStyle = on ? (c === 2 ? "#f0b43c" : "#58d68d") : "#3a3f47"; ctx.fillRect(p[0] - 1.5, p[1] - 1, 3, 2);
    }
  });
  // kitchenette
  add(15.4, 0.15, 2.5, 0.75, ctx => {
    box(ctx, 15.4, 0.15, 0, 2.5, 0.75, 0.88, "#d9d2c3");
    box(ctx, 16.25, 0.22, 0.88, 0.5, 0.45, 0.55, "#3b3f47"); box(ctx, 16.38, 0.62, 0.95, 0.22, 0.1, 0.12, "#c0c4cc");
    box(ctx, 15.6, 0.4, 0.88, 0.12, 0.12, 0.13, "#ffffff"); box(ctx, 15.8, 0.35, 0.88, 0.12, 0.12, 0.13, "#e87ba4");
    box(ctx, 17.1, 0.3, 0.88, 0.6, 0.45, 0.3, "#b0b5bd");
  });
  add(0.2, 12.05, 0.55, 0.55, ctx => {
    box(ctx, 0.2, 12.05, 0, 0.55, 0.55, 0.78, "#e9eef2");
    box(ctx, 0.3, 12.15, 0.78, 0.35, 0.35, 0.45, "rgba(120,190,235,0.85)");
  });
  // lounge sofa under the window
  add(0.15, 7.1, 0.9, 2.6, ctx => {
    box(ctx, 0.15, 7.1, 0, 0.9, 2.6, 0.36, "#4e8a86");
    box(ctx, 0.3, 7.3, 0.36, 0.7, 1.05, 0.1, "#5c9d98"); box(ctx, 0.3, 8.4, 0.36, 0.7, 1.05, 0.1, "#5c9d98");
  });
  add(0.15, 7.1, 0.25, 2.6, ctx => box(ctx, 0.15, 7.1, 0.36, 0.25, 2.6, 0.5, "#447a77"), {block: false, key: 0.27 + 8.0});
  add(0.15, 9.5, 0.9, 0.22, ctx => box(ctx, 0.15, 9.5, 0, 0.9, 0.22, 0.6, "#447a77"), {block: false, key: 0.6 + 9.65});
  add(0.15, 7.1, 0.9, 0.22, ctx => box(ctx, 0.15, 7.1, 0, 0.9, 0.22, 0.6, "#447a77"), {block: false, key: 0.6 + 7.15});
  // bookshelf
  add(0.1, 10, 0.45, 1.5, ctx => {
    box(ctx, 0.1, 10, 0, 0.45, 1.5, 1.9, "#8b6a4a");
    const cols = ["#c0504d", "#4f81bd", "#9bbb59", "#f2c14e", "#8064a2", "#4bacc6"];
    for (let s = 0; s < 3; s++) for (let b = 0; b < 9; b++)
      box(ctx, 0.52, 10.08 + b * 0.15, 0.2 + s * 0.58, 0.04, 0.11, 0.3 + ((b * 7 + s * 3) % 4) * 0.04, cols[(b + s * 2) % 6], null);
  });
  plant(0.25, 0.25, true); plant(4.0, 0.2); plant(17.3, 4.0, true); plant(17.3, 12.3); plant(10.6, 11.2);
  buildRooms();
}

// Long things are added in 1-unit pieces so they sort correctly against the characters.
function piecesX(x0, x1, y, d, draw, opts) {
  for (let x = x0; x < x1 - 1e-6; x += 1) { const w = Math.min(1, x1 - x), first = x === x0, last = x + w >= x1 - 1e-6;
    add(x, y, w, d, ctx => draw(ctx, x, w, first, last), opts); }
}
function piecesY(y0, y1, x, w, draw, opts) {
  for (let y = y0; y < y1 - 1e-6; y += 1) { const d = Math.min(1, y1 - y); add(x, y, w, d, ctx => draw(ctx, y, d), opts); }
}
const BOOKS = ["#c0504d", "#4f81bd", "#9bbb59", "#f2c14e", "#8064a2", "#4bacc6", "#d9822b"];
function buildRooms() {
  const WALLC = "#e4dccb", wall = (ctx, x, w) => { box(ctx, x, FLOOR, 0, w, 0.22, 0.8, WALLC); box(ctx, x, FLOOR, 0.8, w, 0.22, 0.05, "#c9bfa9"); };
  // the low wall between the trading floor and the rooms (doorways at x 6-8 and 13-15) and between the two rooms
  piecesX(0, 6, FLOOR, 0.22, (c, x, w) => wall(c, x, w)); piecesX(8, 13, FLOOR, 0.22, (c, x, w) => wall(c, x, w));
  piecesX(15, 18, FLOOR, 0.22, (c, x, w) => wall(c, x, w));
  const wallY = (ctx, y, d) => { box(ctx, 9, y, 0, 0.22, d, 0.8, WALLC); box(ctx, 9, y, 0.8, 0.22, d, 0.05, "#c9bfa9"); };
  piecesY(FLOOR + 0.22, 16, 9, 0.22, wallY); piecesY(18, D, 9, 0.22, wallY);

  // --- Learning Center: shelves, two study tables (a seat for every agent), the board and a lectern
  piecesX(0.6, 5.6, FLOOR + 0.25, 0.45, (ctx, x, w) => {
    box(ctx, x, FLOOR + 0.25, 0, w, 0.45, 1.75, "#8b6a4a");
    for (let s = 0; s < 3; s++) for (let b = 0; b < Math.floor(w / 0.12); b++)
      box(ctx, x + 0.04 + b * 0.12, FLOOR + 0.62, 0.18 + s * 0.52, 0.09, 0.08, 0.3 + ((b * 5 + s * 3 + Math.round(x)) % 4) * 0.04, BOOKS[(b + s * 2 + Math.round(x)) % 7], null);
  });
  piecesY(18.3, 20.8, 0.1, 0.45, (ctx, y, d) => {
    box(ctx, 0.1, y, 0, 0.45, d, 1.9, "#8b6a4a");
    for (let s = 0; s < 3; s++) for (let b = 0; b < Math.floor(d / 0.13); b++)
      box(ctx, 0.52, y + 0.05 + b * 0.13, 0.2 + s * 0.58, 0.04, 0.1, 0.3 + ((b * 7 + s * 3) % 4) * 0.04, BOOKS[(b + s * 2 + Math.round(y)) % 7], null);
  });
  for (const ty of [15.3, 18.3]) {
    piecesX(2, 7, ty, 1, (ctx, x, w, first, last) => {
      if (first) { box(ctx, x + 0.05, ty + 0.05, 0, 0.1, 0.1, 0.66, WOOD); box(ctx, x + 0.05, ty + 0.85, 0, 0.1, 0.1, 0.66, WOOD); }
      if (last) { box(ctx, x + w - 0.15, ty + 0.05, 0, 0.1, 0.1, 0.66, WOOD); box(ctx, x + w - 0.15, ty + 0.85, 0, 0.1, 0.1, 0.66, WOOD); }
      box(ctx, x, ty, 0.66, w, 1, 0.07, "#c79c6c");
      box(ctx, x + 0.28, ty + 0.12, 0.73, 0.44, 0.32, 0.02, "#f7f3ea");                    // an open notebook at every seat
      box(ctx, x + 0.49, ty + 0.12, 0.75, 0.02, 0.32, 0.01, "#bdb5a4", null);
      if (Math.round(x) % 2) box(ctx, x + 0.7, ty + 0.55, 0.73, 0.18, 0.26, 0.14, BOOKS[Math.round(x + ty) % 7]);
      else { box(ctx, x + 0.75, ty + 0.62, 0.73, 0.06, 0.06, 0.34, "#5a5f69"); box(ctx, x + 0.64, ty + 0.52, 1.02, 0.28, 0.24, 0.1, "#f2c14e"); }
    });
  }
  for (const id of CAMPUS_ORDER) chair(LIB[id].x, LIB[id].y, 0, 1);
  add(1.45, 16.85, 0.45, 0.45, ctx => { box(ctx, 1.55, 16.95, 0, 0.25, 0.25, 0.8, "#7a5a3a"); box(ctx, 1.45, 16.85, 0.8, 0.45, 0.45, 0.12, "#8b6a4a"); });
  add(7.6, 20.1, 0.5, 0.5, ctx => {                    // globe
    box(ctx, 7.75, 20.25, 0, 0.2, 0.2, 0.5, "#6b4f35");
    const [gx, gy] = iso(7.85, 20.35, 0.78); circle(ctx, gx, gy, 9, "#4f81bd"); circle(ctx, gx - 3, gy - 2, 4, "#9bbb59"); circle(ctx, gx + 4, gy + 3, 2.5, "#9bbb59");
  });
  plant(8.3, FLOOR + 0.35); plant(0.25, 17.4);

  // --- Lounge: sofa, coffee table, bean bags, chess, an armchair with a guitar, ping-pong, an easel, an arcade cabinet
  piecesX(10, 13, FLOOR + 0.3, 1, (ctx, x, w, first, last) => {
    box(ctx, x, FLOOR + 0.55, 0, w, 0.75, 0.36, "#c0654a"); box(ctx, x + 0.05, FLOOR + 0.6, 0.36, w - 0.1, 0.65, 0.1, "#d2775b");
    if (first) box(ctx, x, FLOOR + 0.3, 0, 0.2, 1, 0.62, "#a95640");
    if (last) box(ctx, x + w - 0.2, FLOOR + 0.3, 0, 0.2, 1, 0.62, "#a95640");
  });
  piecesX(10, 13, FLOOR + 0.3, 0.25, (ctx, x, w) => box(ctx, x, FLOOR + 0.3, 0, w, 0.25, 0.95, "#a95640"), {block: false});
  add(10.6, 15.0, 1.8, 0.6, ctx => {
    box(ctx, 10.6, 15.0, 0, 1.8, 0.6, 0.32, "#6b4f35"); box(ctx, 10.55, 14.95, 0.32, 1.9, 0.7, 0.05, "#8a6a4a");
    box(ctx, 11.0, 15.15, 0.37, 0.14, 0.14, 0.14, "#f4f1ea"); box(ctx, 11.7, 15.2, 0.37, 0.4, 0.3, 0.04, "#e34948");
  });
  for (const [bx, by, col] of [[15.3, 15.0, "#6a9fd4"], [16.6, 15.0, "#e8a33d"]])
    add(bx - 0.4, by - 0.35, 0.8, 0.7, ctx => { const [gx, gy] = iso(bx, by + 0.1, 0.12);
      ellipse(ctx, gx, gy + 2, 22, 11, shade(col, -0.15)); ellipse(ctx, gx, gy - 3, 19, 10, col); ellipse(ctx, gx - 4, gy - 6, 8, 4, shade(col, 0.25)); },
    {block: false, key: bx + by - 0.4});
  add(14.65, 17.25, 0.7, 0.7, ctx => {
    box(ctx, 14.95, 17.55, 0, 0.1, 0.1, 0.62, "#555"); box(ctx, 14.65, 17.25, 0.62, 0.7, 0.7, 0.05, "#eee6d6");
    for (let i = 0; i < 4; i++) for (let k = 0; k < 4; k++) if ((i + k) % 2) flat(ctx, 14.7 + i * 0.15, 17.3 + k * 0.15, 0.15, 0.15, "#3a3d44", 0.675);
  });
  chair(LOUNGE.chess1[0], LOUNGE.chess1[1], 1, 0, false); chair(LOUNGE.chess2[0], LOUNGE.chess2[1], -1, 0, false);
  add(16.75, 17.0, 0.75, 0.8, ctx => { box(ctx, 16.75, 17.0, 0, 0.75, 0.8, 0.38, "#4e7d5b"); box(ctx, 16.8, 17.05, 0.38, 0.65, 0.7, 0.1, "#5c9468"); });
  add(17.35, 17.0, 0.2, 0.8, ctx => box(ctx, 17.35, 17.0, 0.38, 0.2, 0.8, 0.55, "#43704f"), {block: false, key: 17.45 + 17.4 + 0.05});
  add(17.3, 18.1, 0.4, 0.4, ctx => {                   // guitar on a stand
    const [gx, gy] = iso(17.5, 18.3, 0.05);
    ctx.strokeStyle = "#3a2a1a"; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(gx, gy - 14); ctx.lineTo(gx + 2, gy - 38); ctx.stroke();
    ellipse(ctx, gx - 1, gy - 6, 6, 8, "#b5652e"); ellipse(ctx, gx, gy - 15, 4.5, 5.5, "#c97a3c"); circle(ctx, gx - 0.5, gy - 9, 1.6, "#2b1d12");
  }, {block: false});
  piecesX(10.8, 13.2, 18.4, 1.2, (ctx, x, w, first, last) => {
    if (first || last) { const lx = first ? x + 0.1 : x + w - 0.2; box(ctx, lx, 18.5, 0, 0.1, 0.1, 0.7, "#555"); box(ctx, lx, 19.4, 0, 0.1, 0.1, 0.7, "#555"); }
    box(ctx, x, 18.4, 0.7, w, 1.2, 0.05, "#2f7d4f"); flat(ctx, x, 18.98, w, 0.04, "#f4f4f2", 0.751);
    if (x <= 12 && x + w > 12) box(ctx, 11.97, 18.38, 0.75, 0.06, 1.24, 0.12, "#e9e9e9");
  });
  add(14.6, 19.6, 0.6, 0.3, ctx => {
    box(ctx, 14.62, 19.7, 0, 0.05, 0.05, 1.45, "#7a5a3a"); box(ctx, 15.13, 19.7, 0, 0.05, 0.05, 1.45, "#7a5a3a");
    box(ctx, 14.6, 19.75, 0.6, 0.6, 0.05, 0.62, "#fbf7ee");
    for (const [dx, dz, w, h, c] of [[0.08, 0.95, 0.22, 0.18, "#4f81bd"], [0.32, 0.8, 0.18, 0.25, "#f2c14e"], [0.12, 0.68, 0.36, 0.08, "#9bbb59"]])
      poly(ctx, [iso(14.6 + dx, 19.8, 0.6 + dz), iso(14.6 + dx + w, 19.8, 0.6 + dz), iso(14.6 + dx + w, 19.8, 0.6 + dz - h), iso(14.6 + dx, 19.8, 0.6 + dz - h)], c);
  });
  add(16.8, 19.4, 0.6, 0.6, ctx => {
    box(ctx, 16.8, 19.4, 0, 0.6, 0.6, 1.65, "#2a2350");
    poly(ctx, [iso(16.86, 20.0, 1.35), iso(17.34, 20.0, 1.35), iso(17.34, 20.0, 0.95), iso(16.86, 20.0, 0.95)], "#3fd0e0");
    poly(ctx, [iso(16.8, 20.0, 1.65), iso(17.4, 20.0, 1.65), iso(17.4, 20.0, 1.45), iso(16.8, 20.0, 1.45)], "#e87ba4");
    box(ctx, 16.85, 20.0, 0.8, 0.5, 0.15, 0.05, "#444");
  });
  piecesY(14.3, 15.9, 9.25, 0.45, (ctx, y, d) => {
    box(ctx, 9.25, y, 0, 0.45, d, 1.0, "#8b6a4a");
    for (let s = 0; s < 2; s++) for (let b = 0; b < Math.floor(d / 0.13); b++)
      box(ctx, 9.62, y + 0.05 + b * 0.13, 0.12 + s * 0.45, 0.04, 0.1, 0.28 + ((b * 3 + s) % 3) * 0.04, BOOKS[(b + s * 3 + 2) % 7], null);
  });
  plant(17.3, FLOOR + 0.4, true); plant(9.5, 20.3);
}

// ---- characters ------------------------------------------------------------------------------------------
class Agent {
  constructor(sim, meta) {
    this.sim = sim; this.id = meta.id; this.meta = meta; this.look = LOOKS[meta.id] || LOOKS.technical;
    this.desk = HOME[meta.id]; this.home = this.desk; this.homeKey = "desk"; this.x = this.home.x; this.y = this.home.y;
    this.path = []; this.target = this.home; this.sitting = true; this.front = true; this.flip = true;
    this.phase = 0; this.scene = null; this.bubble = null; this.lastWork = -1e9;
    this.idleAt = performance.now() + 15000 + Math.random() * 50000; this.blink = Math.random() * 4000;
  }
  face(dx, dy) { if (Math.abs(dx) + Math.abs(dy) < 1e-6) return; this.front = dx + dy >= -0.01; this.flip = dx - dy < 0; }
  goTo(spot) {
    this.target = spot; this.sitting = false;
    this.path = Math.hypot(spot.x - this.x, spot.y - this.y) < 0.05 ? [] : findPath(this.x, this.y, spot.x, spot.y);
    if (!this.path.length) this.arrive();
  }
  arrive() { this.x = this.target.x; this.y = this.target.y; this.sitting = !!this.target.sit; this.face(this.target.fx, this.target.fy); }
  arrived() { return !this.path.length && Math.hypot(this.x - this.target.x, this.y - this.target.y) < 0.05; }
  atHome() { return this.target === this.home && this.arrived(); }
  busyGlow() { return performance.now() - this.lastWork < 12000 || (this.bubble && this.atHome()); }
  update(dt) {
    if (!this.path.length) { this.moving = false; return; }
    const [tx, ty] = this.path[0], dx = tx - this.x, dy = ty - this.y, dist = Math.hypot(dx, dy), step = WALK * dt;
    this.moving = true; this.phase += dt * 11; this.face(dx, dy);
    if (dist <= step) { this.x = tx; this.y = ty; this.path.shift(); if (!this.path.length) this.arrive(); }
    else { this.x += dx / dist * step; this.y += dy / dist * step; }
  }
  activity() {
    if (this.scene && this.scene.label) return this.scene.label;
    if (this.moving) return this.target === this.home && this.home === this.desk ? "Walking back to the desk" : "On the way: " + (this.target.label || "").toLowerCase();
    if (this.atHome()) return this.home !== this.desk ? this.home.label : this.busyGlow() ? "Working at the desk" : "At the desk";
    return this.target.label || "Around the office";
  }
  draw(ctx, now, selected) {
    const L = this.look, [sx, fy] = iso(this.x, this.y), shirt = this.sim.color(this.id);
    const sit = this.sitting && !this.moving, bob = this.moving ? Math.abs(Math.sin(this.phase)) * 1.4 : 0;
    const sy = fy - (sit ? 9 : 0) - bob, fl = this.flip ? -1 : 1, talking = this.bubble && now < this.bubble.until;
    if (selected) ellipse(ctx, sx, fy, 15, 7.5, null, rgba(shirt, 0.55 + 0.35 * Math.sin(now / 220)), 2.5);
    ellipse(ctx, sx, fy, 9, 4.2, "rgba(0,0,0,.18)");
    const pants = L.suit || "#363b47";
    if (!sit) {
      const sw = this.moving ? Math.sin(this.phase) * 3 : 0;
      for (const [lx, o] of [[-3.4, sw], [1.2, -sw]]) {
        rrect(ctx, sx + lx + o * 0.5, sy - 15 - Math.max(0, o) * 0.4, 4.2, 14, 1.5, pants);
        rrect(ctx, sx + lx + o * 0.5 - 0.5, sy - 2.2 - Math.max(0, o) * 0.4, 5.2, 2.6, 1.2, "#22252b");
      }
    } else {
      rrect(ctx, sx - 6.5, sy - 4, 13, 5.5, 2, pants);
      if (this.front) { rrect(ctx, sx - 6, sy + 1, 4.4, 5, 1.2, pants); rrect(ctx, sx + 1.6, sy + 1, 4.4, 5, 1.2, pants); }
    }
    const typing = sit && this.atHome() && this.busyGlow() && this.front;
    const swing = this.moving ? Math.sin(this.phase) * 2.5 : 0, sleeve = L.coat ? "#f4f4f2" : (L.suit || shirt);
    if (L.coat) rrect(ctx, sx - 8, sy - 29.5, 16, sit ? 22 : 24, 4, "#f4f4f2");
    for (const s of [-1, 1]) {
      if (typing) rrect(ctx, sx + s * 6.5 - 2, sy - 27 + (Math.sin(now / 70 + s) > 0 ? 1 : 0), 4, 10, 2, sleeve);
      else rrect(ctx, sx + s * 8.2 - 2, sy - 28 - s * swing * 0.3, 4, 13, 2, sleeve);
      circle(ctx, sx + s * (typing ? 6.5 : 8.2), sy - (typing ? 16.5 : 14.5) - s * swing * 0.3, 2.1, L.skin);
    }
    rrect(ctx, sx - 7.5, sy - 30, 15, 17, 4.5, L.suit || shirt);
    if (L.coat) { rrect(ctx, sx - 7.5, sy - 30, 3, 17, 2, "#f4f4f2"); rrect(ctx, sx + 4.5, sy - 30, 3, 17, 2, "#f4f4f2"); }
    if (this.front && L.suit) {
      poly(ctx, [[sx - 3, sy - 30], [sx + 3, sy - 30], [sx, sy - 25]], "#f4f4f2");
      poly(ctx, [[sx - 1.3, sy - 28], [sx + 1.3, sy - 28], [sx + 1.6, sy - 18], [sx, sy - 16.5], [sx - 1.6, sy - 18]], shirt);
    }
    rrect(ctx, sx - 2, sy - 33.5, 4, 4.5, 1, L.skin);
    const hx = sx, hy = sy - 38.5, r = 7.6;
    if (!this.front && L.style !== "bald") circle(ctx, hx, hy, r + 0.6, L.hair); else circle(ctx, hx, hy, r, L.skin);
    hair(ctx, L, hx, hy, r, this.front, fl);
    if (this.front) {
      const ex = hx + fl * 1.4, blink = (now + this.blink) % 4200 < 130;
      ctx.fillStyle = "#1d1d1f";
      for (const s of [-1, 1]) {
        if (blink) ctx.fillRect(ex + s * 2.9 - 1.2, hy - 0.6, 2.4, 0.9);
        else circle(ctx, ex + s * 2.9, hy - 0.3, 1.15, "#1d1d1f");
      }
      if (talking) ellipse(ctx, ex, hy + 4, 1.9, 0.6 + Math.abs(Math.sin(now / 85)) * 1.3, "#7a2e2e");
      else { ctx.beginPath(); ctx.arc(ex, hy + 2.6, 2, 0.15 * Math.PI, 0.85 * Math.PI); ctx.strokeStyle = "#7a3b2e"; ctx.lineWidth = 1; ctx.stroke(); }
      if (L.acc === "glasses") {
        ctx.strokeStyle = "#2b2b2b"; ctx.lineWidth = 0.9;
        for (const s of [-1, 1]) { ctx.beginPath(); ctx.arc(ex + s * 2.9, hy - 0.3, 2.3, 0, Math.PI * 2); ctx.stroke(); }
      }
    }
    if (L.acc === "headset") {
      ctx.strokeStyle = "#2b2b2b"; ctx.lineWidth = 1.6; ctx.beginPath(); ctx.arc(hx, hy, r + 1.2, Math.PI * 1.05, Math.PI * 1.95); ctx.stroke();
      if (this.front) { ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(hx - fl * 7.5, hy + 1); ctx.quadraticCurveTo(hx - fl * 6, hy + 6, hx + fl * 0.5, hy + 5.5); ctx.stroke(); }
      circle(ctx, hx - fl * 7.6, hy + 0.5, 2, "#2b2b2b");
    }
    if (L.acc === "visor") { ctx.strokeStyle = shade(shirt, -0.2); ctx.lineWidth = 2.6; ctx.beginPath(); ctx.arc(hx, hy, r + 0.3, Math.PI * 1.1, Math.PI * 1.9); ctx.stroke(); }
    this.screen = [sx, sy - 46, fy];
  }
}
function hair(ctx, L, cx, cy, r, front, fl) {
  const c = L.hair, s = L.style;
  if (s === "bald") return;
  if (s === "long" || s === "bob") {
    const len = s === "long" ? 11 : 5;
    rrect(ctx, cx - r - 1.2, cy - 2, 3.4, len + 2, 1.5, c); rrect(ctx, cx + r - 2.2, cy - 2, 3.4, len + 2, 1.5, c);
    if (!front) rrect(ctx, cx - r - 1, cy, 2 * r + 2, len, 3, c);
  }
  if (!front) {
    if (s === "bun") circle(ctx, cx, cy - r - 1.5, 3.4, c);
    return;
  }
  ctx.beginPath(); ctx.arc(cx, cy - 0.4, r + 0.9, Math.PI, 0);
  ctx.lineTo(cx + r + 0.9, cy - 1.2);
  ctx.quadraticCurveTo(cx + fl * 2, cy - r * 0.45, cx - r - 0.9, cy - 1.2);
  ctx.closePath(); ctx.fillStyle = c; ctx.fill();
  if (s === "bun") circle(ctx, cx, cy - r - 1.8, 3.4, c);
  if (s === "curly") for (let a = 0; a <= 8; a++) { const t = Math.PI + a * Math.PI / 8; circle(ctx, cx + Math.cos(t) * (r + 0.6), cy + Math.sin(t) * (r + 0.6) - 0.5, 2.6, c); }
  if (s === "spiky") for (let k = -2; k <= 2; k++) poly(ctx, [[cx + k * 3 - 2.2, cy - r + 1], [cx + k * 3 + 2.2, cy - r + 1], [cx + k * 3.6, cy - r - 4]], c);
  if (s === "messy") for (const [dx, dy] of [[-5, -6], [-1, -8.5], [3.5, -7.5], [6, -4]]) circle(ctx, cx + dx, cy + dy, 2.4, c);
  if (s === "slick") { ctx.strokeStyle = shade(c, 0.3); ctx.lineWidth = 0.8; ctx.beginPath(); ctx.moveTo(cx - fl * 2, cy - r); ctx.lineTo(cx - fl * 1, cy - 3); ctx.stroke(); }
}

// ---- the simulation ------------------------------------------------------------------------------------------
const SPEEDS = [1, 60, 300, 900, 3600];
const fmtTime = ms => new Date(ms).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});

function create(root, opts = {}) {
  root.innerHTML = `
    <div class="sim-bar">
      <div class="sim-clock"><span class="sim-time">--:--</span><span class="sim-mode"></span></div>
      <div class="controls">
        <button class="sim-play" aria-label="Pause">Pause</button>
        <span class="sim-speeds" role="group" aria-label="Replay speed"></span>
        <button class="sim-live">Live</button>
        <button class="sim-zoom-out" aria-label="Zoom out">&minus;</button>
        <button class="sim-zoom-in" aria-label="Zoom in">+</button>
        <button class="sim-names" aria-pressed="true">Names</button>
      </div>
    </div>
    <div class="sim-scrub"><div class="sim-ticks"></div><input type="range" class="sim-range" aria-label="Time of day" step="60000"></div>
    <div class="sim-main">
      <div class="sim-stage"><canvas role="img" aria-label="The trading desk office: the agents as characters at work"></canvas></div>
      <aside class="sim-side">
        <div class="sim-who"></div>
        <h3>Office chatter</h3>
        <ol class="sim-chatter" role="log" aria-live="off"></ol>
      </aside>
    </div>`;
  const $ = s => root.querySelector(s), canvas = $("canvas"), ctx = canvas.getContext("2d");
  const sim = {
    agents: {}, data: null, threads: {}, tasks: [], ptr: 0, clock: Date.now(), lastTs: 0, live: true, playing: true,
    speed: 300, pending: [], active: [], floaters: [], selected: null, zoom: 1, pan: [0, 0], names: true, hover: null,
    boards: {brief: null, plan: null, scores: [], orders: [], totalR: 0, trades: 0, memo: null, notes: []}, consumed: new Set(), colors: {},
    screens: null, windows: [], breaks: [],
    color(id) { return this.colors[id] || "#888888"; },
  };
  buildOffice(sim);

  // ---- data in ---------------------------------------------------------------------------------------------
  function setData(data) {
    const newDay = !sim.data || sim.data.day !== data.day || sim.data.mode !== data.mode;
    sim.data = data;
    for (const a of data.agents) {
      sim.colors[a.id] = css("--" + a.color) || "#888888";
      if (!sim.agents[a.id]) sim.agents[a.id] = new Agent(sim, a); else sim.agents[a.id].meta = a;
    }
    sim.tasks = data.tasks.filter(t => t.ts).map((t, i) => ({...t, ms: Date.parse(t.ts), k: i}));
    sim.threads = {};
    for (const th of data.threads) if (th.kind === "debate") sim.threads[th.trade_id] = th;
    sim.start = Date.parse(data.start); sim.end = Date.parse(data.end);
    campusPrep();
    const range = $(".sim-range"); range.min = sim.start; range.max = sim.end;
    drawTicks();
    if (newDay) {
      sim.live = data.is_today;
      if (sim.live) { sim.playing = true; seek(Date.now() - 20 * 60000, true); sim.clock = Date.now(); }
      else { sim.playing = true; sim.speed = 300; seek(Math.max(sim.start, (sim.tasks[0]?.ms || sim.start) - 20 * 60000)); }
    } else {
      sim.ptr = sim.tasks.findIndex(t => t.ms > sim.lastTs); if (sim.ptr < 0) sim.ptr = sim.tasks.length;
    }
    renderControls(); renderWho();
  }
  function drawTicks() {
    const span = sim.end - sim.start;
    $(".sim-ticks").innerHTML = sim.tasks.map(t =>
      `<i style="left:${((t.ms - sim.start) / span * 100).toFixed(2)}%;background:${sim.color(t.agent)}"></i>`).join("");
  }

  // ---- scenes ----------------------------------------------------------------------------------------------
  const factor = () => sim.live ? 1 : sim.speed >= 3600 ? 0.5 : sim.speed >= 900 ? 0.65 : sim.speed >= 300 ? 0.85 : 1;
  const dur = text => clamp(1.3 + String(text).length / 24, 2.2, 7) * factor();
  const tone = t => ({error: "bad", bad: "bad", good: "good", warn: "warn"}[t.level] || "");
  const say = (id, text, tn = "", ts) => ({say: id, text: short(text, 170), tone: tn, ts});

  function scenesFor(t) {
    const a = t.agent;
    if (t.trade_id != null && sim.threads[t.trade_id] && ["technical", "bull", "bear", "judge", "risk", "executor"].includes(a)
        && !/^Graded/.test(t.title)) {
      if (sim.consumed.has(t.trade_id)) return null;
      sim.consumed.add(t.trade_id);
      return debateScene(sim.threads[t.trade_id], t);
    }
    if (a === "research" && t.title.startsWith("Research brief"))
      return visit(t, "whiteboard", () => setBrief(t), "Writing the market brief on the whiteboard",
        "New brief: " + t.detail.replace(/^Research brief:\s*/, ""));
    if (a === "judge" && t.kind === "plan")
      return visit(t, "whiteboard", () => { sim.boards.plan = t; }, "Pinning the plan on the whiteboard", t.title);
    if (a === "scorekeeper" && t.title.startsWith("Graded"))
      return visit(t, "scoreboard", () => addScore(t), "Posting a result on the scoreboard", t.title);
    if (t.kind === "teach") {
      const memo = t.phase === "memo", sc = visit(t, "lectern", memo ? () => setMemo(t) : null,
        memo ? "Writing the desk memo on the Learning Center board" : "Teaching the desk what they learned", t.title);
      sc.lock = "lectern";
      return sc;
    }
    if (t.kind === "study" && t.phase === "note")
      return {agents: [a], label: "Writing up study notes", ts: t.ms, steps: [{home: [a], wait: true}, {fx: () => addNote(t)}, say(a, t.title, "", t.ms)],
        onDrop: () => addNote(t)};
    if (t.kind === "lounge") {
      const b = sim.breaks.find(b => b.agent === a && t.ms >= b.s - 300000 && t.ms <= b.e + 1800000);
      return {agents: [a], label: "In the lounge: " + (t.activity || "taking a break"), ts: t.ms,
        steps: [{go: {[a]: "lounge:" + (b ? b.spot : "sofaA")}}, say(a, t.title.replace(/^.*? in the lounge, /, ""), "", t.ms), {idleWait: 4}, {home: [a]}]};
    }
    if (a === "lab") return visit(t, null, null, "At the lab bench", t.title);
    if (a === "executor" && t.title.startsWith("Placed order")) addOrder(t);
    return {agents: [a], label: "Working at the desk", ts: t.ms, steps: [{home: [a], wait: true}, say(a, t.title, tone(t), t.ms)]};
  }
  function visit(t, spot, fx, label, text) {
    const a = t.agent, steps = [];
    if (spot) steps.push({go: {[a]: spot}});
    if (fx) steps.push({fx});
    steps.push(say(a, text, tone(t), t.ms));
    if (spot) steps.push({home: [a]});
    return {agents: [a], label, ts: t.ms, steps, onDrop: fx};
  }
  function debateScene(th, t) {
    const posts = th.posts.filter(p => p.agent !== "scorekeeper" && MEET[p.agent]);
    const who = [...new Set(["technical", ...posts.map(p => p.agent)])];
    const real = !th.shadow;
    const steps = [say("technical", `New setup: ${th.title}. Bringing it to the table.`, "", t.ms), {go: Object.fromEntries(who.map(id => [id, "meet:" + id]))}];
    for (const p of posts) {
      const tn = p.agent === "judge" ? (th.verdict === "skip" ? "bad" : th.verdict === "half" ? "warn" : "good") :
        p.agent === "risk" && th.shadow ? "warn" : "";
      steps.push(say(p.agent, (p.meta && p.meta !== "rebuttal" ? `(${p.meta}) ` : p.meta === "rebuttal" ? "Rebuttal: " : "") + p.text, tn, t.ms));
      if (p.agent === "judge" && th.verdict) steps.push({fx: () => float(iso(13.5, 7, 1.4), th.verdict.toUpperCase(),
        th.verdict === "skip" ? "#d03b3b" : th.verdict === "half" ? "#c98500" : "#0ca30c", 18)});
    }
    steps.push({home: who});
    const agents = real ? [...who, "executor"] : who;
    if (real) steps.push({home: ["executor"], wait: true}, say("executor", `Order sent: ${th.title.split(" · ")[0]}.`, "good", t.ms),
      {fx: () => addOrder({title: "Placed order " + th.title, ms: t.ms})});
    return {agents, label: `In the debate on ${th.title.split(" · ")[0]}`, ts: t.ms, steps, debate: true,
      onDrop: () => chatter("judge", `${th.title}: ${(th.verdict || "decided").toUpperCase()}`, "", t.ms)};
  }
  function setMemo(t) { sim.boards.memo = {text: t.detail.replace(/^Desk memo for [^:]+:\s*/, ""), at: t.ms, session: t.session || ""}; }
  function addNote(t) {
    if (sim.boards.notes.some(n => n.k === t.k)) return;
    sim.boards.notes.unshift({k: t.k, agent: t.agent, title: t.title}); sim.boards.notes = sim.boards.notes.slice(0, 6);
  }
  // Where each agent belongs right now: its desk, its library seat (study hour / briefing) or the lounge (its break).
  function campusPrep() {
    const c = sim.data.campus || {}, taken = [];
    sim.windows = (c.windows || []).map(w => ({...w, s: Date.parse(w.start), e: Date.parse(w.end)}));
    sim.breaks = (c.lounge || []).map(b => ({...b, s: Date.parse(b.start), e: Date.parse(b.end)})).sort((p, q) => p.s - q.s).map(b => {
      const t = sim.tasks.find(t => t.kind === "lounge" && t.agent === b.agent && t.ms >= b.s - 300000 && t.ms <= b.e + 1800000);
      const act = (t && t.activity) || "", want = (LOUNGE_ACTS.find(([re]) => re.test(act)) || [null, []])[1];
      const busy = new Set(taken.filter(x => x.s < b.e && x.e > b.s).map(x => x.spot));
      const spot = [...want, ...LOUNGE_ANY].find(k => !busy.has(k)) || "sofaA";
      taken.push({spot, s: b.s, e: b.e});
      return {...b, spot, activity: act};
    });
    for (const a of Object.values(sim.agents)) a.homeKey = null;
  }
  function homeAt(a, t) {
    const b = sim.breaks.find(b => b.agent === a.id && t >= b.s && t < b.e);
    if (b) return [{...SPOTS["lounge:" + b.spot], label: b.activity ? "In the lounge: " + b.activity : "On a break in the lounge"}, "lounge:" + b.spot + b.s];
    const w = sim.windows.find(w => t >= w.s && t < w.e);
    if (w && LIB[a.id]) return [{...LIB[a.id], label: w.kind === "study" ? `Studying in the Learning Center (last hour of ${w.session})`
      : `At the ${w.session} open briefing in the Learning Center`}, "lib:" + w.kind + w.s];
    return [a.desk, "desk"];
  }
  function updateHomes(snap) {
    for (const a of Object.values(sim.agents)) {
      const [h, key] = homeAt(a, sim.clock);
      if (key === a.homeKey) continue;
      const wasHome = !a.scene && a.target === a.home;
      a.home = h; a.homeKey = key;
      if (snap) { if (!a.scene) { a.path = []; a.target = h; a.arrive(); } }
      else if (wasHome) a.goTo(h);
    }
  }
  function setBrief(t) {
    const th = sim.data.threads.find(x => x.kind === "brief" && x.ts === t.ts);
    sim.boards.brief = {text: t.detail.replace(/^Research brief:\s*/, ""), at: t.ms, markets: th?.markets || null};
  }
  function addScore(t) {
    const r = t.r ?? 0, virtual = /\(virtual\)/.test(t.title);
    sim.boards.scores.unshift({text: t.title.replace(/^Graded /, "").replace(/:.*$/, ""), r, virtual});
    sim.boards.scores = sim.boards.scores.slice(0, 7);
    if (!virtual) sim.boards.totalR += r;
    float(iso(0, 3.3, 2.3), (r > 0 ? "+" : "") + r.toFixed(2) + "R", r > 0 ? "#0ca30c" : "#d03b3b", 15);
  }
  function addOrder(t) {
    sim.boards.orders.unshift(t.title.replace(/^Placed order /, "")); sim.boards.orders = sim.boards.orders.slice(0, 5);
    sim.boards.trades += 1;
  }
  function float(p, text, color, size = 13) { sim.floaters.push({x: p[0], y: p[1], text, color, size, t0: performance.now()}); }

  function enqueue(t) {
    const sc = scenesFor(t);
    if (!sc) return;
    if (sim.pending.length > 14) {
      const i = sim.pending.findIndex(s => !s.debate);
      const drop = sim.pending.splice(i >= 0 ? i : 0, 1)[0];
      drop.onDrop && drop.onDrop();
      const line = drop.steps.find(s => s.say);
      if (line) chatter(line.say, line.text, line.tone, drop.ts);
    }
    if (sc.debate && sim.pending.filter(s => s.debate).length >= 3) { sc.onDrop(); return; }
    sim.pending.push(sc);
  }
  function startable() {
    const reserved = new Set();
    for (const sc of [...sim.pending]) {
      const ok = sc.agents.every(id => sim.agents[id] && !reserved.has(id) && (!sim.agents[id].scene || sim.agents[id].scene.idle))
        && !(sc.lock && (reserved.has(sc.lock) || sim.active.some(s => s.lock === sc.lock)));
      if (ok) {
        for (const id of sc.agents) { const cur = sim.agents[id].scene; if (cur) endScene(cur); }
        sim.pending.splice(sim.pending.indexOf(sc), 1); sc.i = 0; sc.t = 0; sc.begun = false;
        for (const id of sc.agents) sim.agents[id].scene = sc;
        sim.active.push(sc);
      }
      sc.agents.forEach(id => reserved.add(id));
      if (sc.lock) reserved.add(sc.lock);
    }
  }
  function endScene(sc) {
    sim.active.splice(sim.active.indexOf(sc), 1);
    for (const id of sc.agents) if (sim.agents[id]?.scene === sc) sim.agents[id].scene = null;
  }
  function runScene(sc, dt) {
    sc.t += dt;
    for (let guard = 0; guard < 20; guard++) {
      const st = sc.steps[sc.i];
      if (!st) return endScene(sc);
      if (!sc.begun) {
        sc.begun = true; sc.t = 0;
        if (st.go) for (const [id, s] of Object.entries(st.go)) sim.agents[id].goTo(SPOTS[s]);
        if (st.home) for (const id of st.home) { const a = sim.agents[id]; if (a.target !== a.home || !a.arrived()) a.goTo(a.home); }
        if (st.fx) st.fx();
        if (st.say) {
          const a = sim.agents[st.say], d = dur(st.text);
          a.bubble = {text: st.text, tone: st.tone, until: performance.now() + d * 1000, from: performance.now()};
          a.lastWork = performance.now();
          chatter(st.say, st.text, st.tone, st.ts);
          st.d = d;
        }
      }
      let done = true;
      if (st.go) done = Object.keys(st.go).every(id => sim.agents[id].arrived()) || sc.t > 30;
      if (st.home && st.wait) done = st.home.every(id => sim.agents[id].arrived()) || sc.t > 30;
      if (st.say) done = sc.t >= st.d;
      if (st.idleWait) done = sc.t >= st.idleWait;
      if (!done) return;
      sc.i++; sc.begun = false; sc.t = 0;
    }
  }
  function idle(now) {
    for (const a of Object.values(sim.agents)) {
      if (a.scene || now < a.idleAt || a.homeKey !== "desk" || sim.pending.some(s => s.agents.includes(a.id))) continue;
      a.idleAt = now + 35000 + Math.random() * 70000;
      const taken = new Set(Object.values(sim.agents).map(b => b.target));
      const options = IDLE.filter(s => !taken.has(SPOTS[s]));
      if (!options.length) continue;
      const spot = options[Math.floor(Math.random() * options.length)];
      const sc = {agents: [a.id], idle: true, label: SPOTS[spot].label,
        steps: [{go: {[a.id]: spot}}, {idleWait: 5 + Math.random() * 8}, {home: [a.id]}], i: 0, t: 0, begun: false};
      a.scene = sc; sim.active.push(sc);
    }
  }

  // ---- chatter + side panel --------------------------------------------------------------------------------
  function chatter(id, text, tn, ts) {
    const a = sim.agents[id]; if (!a) return;
    const li = document.createElement("li");
    li.className = "tone-" + (tn || "none");
    li.style.setProperty("--seat", sim.color(id));
    li.innerHTML = `<span class="t">${ts ? fmtTime(ts) : ""}</span><b></b> <span class="m"></span>`;
    li.querySelector("b").textContent = a.meta.name; li.querySelector(".m").textContent = text;
    const ol = $(".sim-chatter"); ol.prepend(li);
    while (ol.children.length > 80) ol.lastChild.remove();
  }
  function renderWho() {
    const el = $(".sim-who");
    if (!sim.selected || !sim.agents[sim.selected]) {
      el.innerHTML = `<p class="sim-hint">Click a character to see what they're doing. Click again to let go.</p>`; return;
    }
    const a = sim.agents[sim.selected], m = a.meta, mine = sim.tasks.filter(t => t.agent === a.id && t.ms <= sim.clock);
    el.innerHTML = `<div class="sim-who-head" style="--seat:${sim.color(a.id)}"><span class="dot"></span><div><b></b><div class="role"></div></div></div>
      <div class="sim-doing"></div><div class="sim-count"></div><ul></ul>`;
    el.querySelector("b").textContent = m.name;
    el.querySelector(".role").textContent = `${m.role} · ${m.runs}`;
    el.querySelector(".sim-count").textContent = `${mine.length} task${mine.length === 1 ? "" : "s"} so far ${sim.live ? "today" : "this day"}`;
    el.querySelector("ul").innerHTML = mine.slice(-4).reverse().map(t => `<li><span>${fmtTime(t.ms)}</span> </li>`).join("");
    [...el.querySelectorAll("li")].forEach((li, i) => li.append(mine.slice(-4).reverse()[i].title));
    const c = sim.data.campus || {}, p = (c.personas || {})[a.id], note = [...(c.notes || [])].reverse().find(n => n.agent === a.id);
    if (p) {
      const d = document.createElement("div"); d.className = "sim-persona";
      d.textContent = `Personality: ${p.traits}. Into ${(p.interests || []).join(", ") || "still finding out"}. Mood: ${p.mood || "calm"}.`;
      el.append(d);
    }
    if (note) {
      const d = document.createElement("div"); d.className = "sim-persona";
      d.textContent = `Latest study note: ${note.topic}. ${note.apply || ""}`;
      el.append(d);
    }
    updateDoing();
  }
  function updateDoing() {
    const el = root.querySelector(".sim-doing");
    if (el && sim.selected && sim.agents[sim.selected]) el.textContent = "Now: " + sim.agents[sim.selected].activity();
  }

  // ---- controls ----------------------------------------------------------------------------------------------
  function renderControls() {
    $(".sim-speeds").innerHTML = SPEEDS.slice(1).map(s => `<button data-s="${s}" class="${!sim.live && sim.speed === s ? "on" : ""}"
      aria-pressed="${!sim.live && sim.speed === s}">${s}×</button>`).join("");
    $(".sim-speeds").querySelectorAll("button").forEach(b => b.onclick = () => {
      sim.speed = +b.dataset.s; if (sim.live) { sim.live = false; } sim.playing = true; renderControls();
    });
    $(".sim-play").textContent = sim.playing ? "Pause" : "Play";
    $(".sim-play").setAttribute("aria-label", sim.playing ? "Pause" : "Play");
    $(".sim-live").style.display = sim.data?.is_today ? "" : "none";
    $(".sim-live").classList.toggle("on", sim.live);
    $(".sim-mode").textContent = sim.live ? "Live" : sim.playing ? `Replay ${sim.speed}×` : "Paused";
    $(".sim-mode").className = "sim-mode" + (sim.live ? " live" : "");
    $(".sim-names").setAttribute("aria-pressed", sim.names);
  }
  $(".sim-play").onclick = () => {
    if (sim.live) { sim.live = false; sim.playing = false; }
    else {
      if (!sim.playing && sim.clock >= sim.end - 60000) seek(sim.start);
      sim.playing = !sim.playing;
    }
    renderControls();
  };
  $(".sim-live").onclick = () => { sim.live = true; sim.playing = true; seek(Date.now() - 5 * 60000, true); sim.clock = Date.now(); renderControls(); };
  $(".sim-zoom-in").onclick = () => { sim.zoom = Math.min(3, sim.zoom * 1.5); };
  $(".sim-zoom-out").onclick = () => { sim.zoom = Math.max(1, sim.zoom / 1.5); if (sim.zoom === 1) sim.pan = [0, 0]; };
  $(".sim-names").onclick = () => { sim.names = !sim.names; renderControls(); };
  $(".sim-range").oninput = e => { sim.live = false; seek(+e.target.value); renderControls(); };

  function seek(ms, keepLive = false) {
    for (const sc of [...sim.active]) endScene(sc);
    sim.pending = []; sim.floaters = []; sim.consumed = new Set();
    sim.boards = {brief: null, plan: null, scores: [], orders: [], totalR: 0, trades: 0, memo: null, notes: []};
    for (const a of Object.values(sim.agents)) { a.path = []; a.target = a.home; a.arrive(); a.bubble = null; a.scene = null; }
    sim.clock = clamp(ms, sim.start ?? ms, sim.end ?? ms); sim.lastTs = sim.clock;
    for (const a of Object.values(sim.agents)) a.homeKey = null;
    updateHomes(true);
    const m = sim.data && sim.data.campus && sim.data.campus.memo;
    if (m && Date.parse(m.at) <= sim.clock) sim.boards.memo = {text: m.text, at: Date.parse(m.at), session: m.session};
    // catch the boards up to this moment
    for (const t of sim.tasks) {
      if (t.ms > sim.clock) break;
      if (t.agent === "research" && t.title.startsWith("Research brief")) setBrief(t);
      else if (t.agent === "judge" && t.kind === "plan") sim.boards.plan = t;
      else if (t.agent === "scorekeeper" && t.title.startsWith("Graded")) {
        const r = t.r ?? 0, virtual = /\(virtual\)/.test(t.title);
        sim.boards.scores.unshift({text: t.title.replace(/^Graded /, "").replace(/:.*$/, ""), r, virtual});
        if (!virtual) sim.boards.totalR += r;
      } else if (t.agent === "executor" && t.title.startsWith("Placed order")) addOrder(t);
      else if (t.kind === "teach" && t.phase === "memo") setMemo(t);
      else if (t.kind === "study" && t.phase === "note") addNote(t);
      if (t.trade_id != null && sim.threads[t.trade_id] && t.agent === "executor") sim.consumed.add(t.trade_id);
    }
    for (const id of Object.keys(sim.threads)) {   // debates already over by this moment don't replay
      const th = sim.threads[id]; if (Date.parse(th.ts) <= sim.clock) sim.consumed.add(+id);
    }
    sim.boards.scores = sim.boards.scores.slice(0, 7);
    sim.ptr = sim.tasks.findIndex(t => t.ms > sim.clock); if (sim.ptr < 0) sim.ptr = sim.tasks.length;
    if (!keepLive) sim.live = false;
  }

  // ---- input -------------------------------------------------------------------------------------------------
  let view = {s: 1, ox: 0, oy: 0}, drag = null;
  const toScene = e => { const r = canvas.getBoundingClientRect(); return [(e.clientX - r.left - view.ox) / view.s, (e.clientY - r.top - view.oy) / view.s]; };
  function hit(e) {
    const [x, y] = toScene(e);
    let best = null, bd = 1e9;
    for (const a of Object.values(sim.agents)) {
      if (!a.screen) continue;
      const [sx, top, feet] = a.screen;
      if (Math.abs(x - sx) < 13 && y > top && y < feet + 4) { const d = Math.abs(x - sx); if (d < bd) { bd = d; best = a.id; } }
    }
    return best;
  }
  function onScreens(e) {                // the market screens on the back wall (x 0.8-7.5, height 0.55-3.05)
    const [px, py] = toScene(e), wx = px / (TW / 2), wz = (wx * TH / 2 - py) / ZH;
    return wx >= 0.8 && wx <= 7.5 && wz >= 0.55 && wz <= 3.05;
  }
  canvas.addEventListener("pointerdown", e => { drag = {x: e.clientX, y: e.clientY, pan: [...sim.pan], moved: false}; });
  canvas.addEventListener("pointermove", e => {
    if (drag && sim.zoom > 1) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) { drag.moved = true; sim.pan = [drag.pan[0] + dx / view.s, drag.pan[1] + dy / view.s]; sim.follow = false; }
    }
    sim.hover = hit(e); canvas.style.cursor = sim.hover || (onScreens(e) && opts.onScreens) ? "pointer" : sim.zoom > 1 ? "grab" : "default";
  });
  canvas.addEventListener("pointerup", e => {
    if (drag && !drag.moved) {
      const id = hit(e);
      if (id) { sim.follow = true; opts.onSelect && opts.onSelect(id); }
      else if (onScreens(e) && opts.onScreens) opts.onScreens();
      else if (sim.selected) opts.onSelect && opts.onSelect(sim.selected);   // click on the floor lets go
    }
    drag = null;
  });
  canvas.addEventListener("pointerleave", () => { drag = null; sim.hover = null; });

  // ---- rendering -------------------------------------------------------------------------------------------
  function sky(h) {
    const st = [[0, "#0e1630"], [5, "#1a2445"], [6.5, "#f2a97f"], [8, "#a9d6f2"], [17, "#a9d6f2"], [18.8, "#f08f63"], [20.2, "#26305e"], [24, "#0e1630"]];
    for (let i = 0; i < st.length - 1; i++) if (h >= st[i][0] && h <= st[i + 1][0]) {
      const p = (h - st[i][0]) / (st[i + 1][0] - st[i][0]), a = rgbOf(st[i][1]), b = rgbOf(st[i + 1][1]);
      return `rgb(${a.map((v, k) => Math.round(v + (b[k] - v) * p)).join(",")})`;
    }
    return st[0][1];
  }
  const darkness = h => h < 5 || h > 20.5 ? 0.34 : h < 7 ? 0.34 * (7 - h) / 2 : h > 18.5 ? 0.34 * (h - 18.5) / 2 : 0;
  function windowPane(w, h, hour, seed) {
    ctx.fillStyle = "#f6f3ec"; ctx.fillRect(-3, -3, w + 6, h + 6);
    const g = ctx.createLinearGradient(0, 0, 0, h); g.addColorStop(0, sky(hour)); g.addColorStop(1, sky((hour + 0.6) % 24));
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
    const night = darkness(hour) > 0.2;
    if (night) for (let i = 0; i < 9; i++) circle(ctx, (seed * 37 + i * 53) % w, (i * 29 + seed * 11) % (h * 0.5), 0.8, "rgba(255,255,255,.8)");
    else if (hour > 6 && hour < 19.5) circle(ctx, w * ((hour - 6) / 13.5), h * 0.25 + Math.abs(hour - 12.7) * 2.5, 5, "#ffe9a8");
    for (let i = 0; i < 6; i++) {
      const bw = 10 + ((i * 7 + seed) % 9), bh = h * (0.3 + ((i * 13 + seed * 5) % 40) / 100), bx = i * (w / 6) + ((i + seed) % 4);
      ctx.fillStyle = night ? "#1f2438" : "#7d8aa0"; ctx.fillRect(bx, h - bh, bw, bh);
      if (night) for (let k = 0; k < 4; k++) if ((i + k + seed) % 3) { ctx.fillStyle = "#f5d67a"; ctx.fillRect(bx + 2 + (k % 2) * 4, h - bh + 4 + k * 6, 2, 2); }
    }
    ctx.fillStyle = "#f6f3ec"; ctx.fillRect(w / 2 - 1.5, 0, 3, h); ctx.fillRect(0, h * 0.55, w, 2.5);
  }
  function drawWalls(hour, now) {
    box(ctx, -0.22, -0.22, 0, 0.22, D + 0.22, WALL, "#e2dac8");
    box(ctx, 0, -0.22, 0, W, 0.22, WALL, "#efe9dc");
    box(ctx, 0, 0, 0, W, 0.04, 0.14, "#cfc6b3", null); box(ctx, 0, 0, 0, 0.04, D, 0.14, "#c9c0ad", null);
    // the market screens: the big one follows the market the desk is on, the three small ones are this week's majors
    onBackWall(ctx, 0.8, 4.55, 0.55, 3.05, (w, h) => drawScreen(w, h, sim.screens && sim.screens.now, true));
    [[2.3, 3.05], [1.43, 2.18], [0.55, 1.3]].forEach(([z0, z1], i) =>
      onBackWall(ctx, 4.75, 7.5, z0, z1, (w, h) => drawScreen(w, h, sim.screens && sim.screens.majors[i], false)));
    onLeftWall(ctx, 13.9, 18.3, 0.95, 2.75, (w, h) => drawLibraryBoard(w, h));
    onLeftWall(ctx, 7.1, 9.6, 1.0, 2.55, (w, h) => windowPane(w, h, hour, 7));
    const name = (sim.agents.judge?.meta.name || "TIIM").toUpperCase();
    onBackWall(ctx, 9.6, 13.4, 2.62, 3.05, (w, h) => {
      ctx.fillStyle = "#2a2f3a"; ctx.font = "700 11px system-ui"; ctx.textAlign = "center";
      ctx.fillText(`${name} TRADING DESK`, w / 2, h - 3); ctx.textAlign = "left";
    });
    onBackWall(ctx, 9.6, 13.4, 1.0, 2.5, (w, h) => {        // whiteboard: market brief + plan
      ctx.fillStyle = "#9aa0a8"; ctx.fillRect(-3, -3, w + 6, h + 6); ctx.fillStyle = "#fbfbf8"; ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = "#2a78d6"; ctx.font = "700 8px system-ui"; ctx.fillText("MARKET BRIEF", 5, 10);
      const b = sim.boards.brief;
      ctx.fillStyle = "#333"; ctx.font = "7px system-ui";
      if (b) {
        ctx.fillStyle = "#888"; ctx.fillText(fmtTime(b.at), w - 26, 10); ctx.fillStyle = "#333";
        wrap(ctx, b.text, w - 10, 3).forEach((l, i) => ctx.fillText(l, 5, 20 + i * 8.5));
        let x = 5;
        for (const [s, m] of Object.entries(b.markets || {}).slice(0, 5)) {
          const c = m.bias === "bull" ? "#0a8a0a" : m.bias === "bear" ? "#c0392b" : "#777";
          ctx.fillStyle = c; ctx.font = "700 7px system-ui";
          const label = `${s} ${m.bias === "bull" ? "▲" : m.bias === "bear" ? "▼" : "•"}`;
          ctx.fillText(label, x, 47); x += ctx.measureText(label).width + 6;
        }
      } else ctx.fillText("No brief yet today.", 5, 22);
      if (sim.boards.plan) { ctx.fillStyle = "#b06a00"; ctx.font = "7px system-ui"; ctx.fillText(short(sim.boards.plan.title, 60), 5, h - 4); }
    });
    onBackWall(ctx, 14.6, 17.7, 1.6, 2.85, (w, h) => {     // TV: orders + day's result
      rrect(ctx, -3, -3, w + 6, h + 6, 3, "#15171b"); ctx.fillStyle = "#0e2233"; ctx.fillRect(0, 0, w, h);
      ctx.font = "700 8px system-ui"; ctx.fillStyle = "#7fd3ff"; ctx.fillText("ORDERS", 5, 10);
      const tr = sim.boards.totalR;
      ctx.fillStyle = tr > 0 ? "#6ee36e" : tr < 0 ? "#ff7b7b" : "#cfd8e3"; ctx.textAlign = "right";
      ctx.fillText(`${tr >= 0 ? "+" : ""}${tr.toFixed(2)}R today`, w - 5, 10); ctx.textAlign = "left";
      ctx.font = "7px system-ui"; ctx.fillStyle = "#cfd8e3";
      const lines = sim.boards.orders.length ? sim.boards.orders : ["No orders yet today."];
      lines.slice(0, 4).forEach((l, i) => ctx.fillText(short(l, 34), 5, 21 + i * 8.5));
    });
    onLeftWall(ctx, 1.6, 5.2, 1.0, 2.5, (w, h) => {         // scoreboard
      rrect(ctx, -3, -3, w + 6, h + 6, 2, "#6b4f35"); ctx.fillStyle = "#24352c"; ctx.fillRect(0, 0, w, h);
      ctx.font = "700 8px system-ui"; ctx.fillStyle = "#f3f0e6"; ctx.fillText("SCOREBOARD", 5, 10);
      ctx.font = "7px system-ui";
      if (!sim.boards.scores.length) { ctx.fillStyle = "#c9d6cc"; ctx.fillText("No closed trades yet.", 5, 21); }
      sim.boards.scores.slice(0, 5).forEach((s, i) => {
        ctx.fillStyle = s.virtual ? "#9fb0a5" : "#f3f0e6"; ctx.fillText(short(s.text, 22) + (s.virtual ? " (v)" : ""), 5, 21 + i * 8.5);
        ctx.fillStyle = s.r > 0 ? "#8ef08e" : "#ff9a9a"; ctx.textAlign = "right";
        ctx.fillText(`${s.r > 0 ? "+" : ""}${s.r.toFixed(2)}R`, w - 5, 21 + i * 8.5); ctx.textAlign = "left";
      });
    });
    onLeftWall(ctx, 10.3, 11.1, 2.3, 3.0, (w, h) => {       // wall clock shows the office's time
      const cx = w / 2, cy = h / 2, r = Math.min(w, h) / 2 - 1, d = new Date(sim.clock);
      circle(ctx, cx, cy, r, "#fdfdfb"); ctx.strokeStyle = "#333"; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.arc(cx, cy, r, 0, 7); ctx.stroke();
      const hand = (a, len, lw) => { ctx.lineWidth = lw; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.sin(a) * len, cy - Math.cos(a) * len); ctx.stroke(); };
      hand((d.getHours() % 12 + d.getMinutes() / 60) / 12 * Math.PI * 2, r * 0.5, 1.6); hand(d.getMinutes() / 60 * Math.PI * 2, r * 0.8, 1);
    });
  }
  function drawScreen(w, h, scr, big) {
    rrect(ctx, -2.5, -2.5, w + 5, h + 5, 2, "#15171b"); ctx.fillStyle = "#0b1620"; ctx.fillRect(0, 0, w, h);
    const v = scr && scr.view, hd = big ? 12 : 8;
    ctx.font = `700 ${big ? 7.5 : 6}px system-ui`;
    if (!v || !v.close || !v.close.length) { ctx.fillStyle = "#5f7387"; ctx.fillText(sim.screens ? "No chart yet" : "Loading…", 4, hd); return; }
    const n = big ? 72 : 46, k = Math.max(0, v.close.length - n), ch = h - hd - 3;
    const o = v.open.slice(k), hi = v.high.slice(k), lo = v.low.slice(k), c = v.close.slice(k), times = v.t.slice(k);
    const ok = a => a.filter(x => x != null);
    let mn = Math.min(...ok(lo)), mx = Math.max(...ok(hi));
    const pad = (mx - mn) * 0.08 || 1; mn -= pad; mx += pad;
    const Y = p => hd + 1 + (mx - p) / (mx - mn) * ch, bw = (w - 4) / c.length, X = i => 2 + i * bw + bw / 2;
    for (const z of v.zones || []) {
      if (z.bottom > mx || z.top < mn) continue;
      const y0 = Y(Math.min(z.top, mx)), y1 = Y(Math.max(z.bottom, mn));
      ctx.fillStyle = z.kind === "demand" ? "rgba(57,135,229,.25)" : "rgba(235,104,52,.25)"; ctx.fillRect(2, y0, w - 4, Math.max(1, y1 - y0));
    }
    for (let i = 0; i < c.length; i++) {
      if (c[i] == null || o[i] == null) continue;
      const up = c[i] >= o[i]; ctx.strokeStyle = ctx.fillStyle = up ? "#22c08a" : "#ef5a5a"; ctx.lineWidth = 0.5;
      ctx.beginPath(); ctx.moveTo(X(i), Y(hi[i])); ctx.lineTo(X(i), Y(lo[i])); ctx.stroke();
      const y0 = Y(Math.max(o[i], c[i])); ctx.fillRect(X(i) - bw * 0.33, y0, Math.max(0.5, bw * 0.66), Math.max(0.5, Y(Math.min(o[i], c[i])) - y0));
    }
    for (const [ser, col] of [[(v.ema50 || []).slice(k), "#5aa2f0"], [(v.ema200 || []).slice(k), "#a99cf5"]]) {
      ctx.strokeStyle = col; ctx.lineWidth = big ? 0.9 : 0.7; ctx.beginPath(); let on = false;
      ser.forEach((p, i) => { if (p == null) return; on ? ctx.lineTo(X(i), Y(p)) : ctx.moveTo(X(i), Y(p)); on = true; }); ctx.stroke();
    }
    if (big) {
      const at = new Map(times.map((t, i) => [t, i]));
      ctx.font = "700 4.5px system-ui"; ctx.textAlign = "center";
      for (const s of v.swings || []) {
        const i = at.get(s.t); if (i == null || !s.label) continue;
        ctx.fillStyle = s.kind === "high" ? "#ffb4a0" : "#a8e6c4"; ctx.fillText(s.label, X(i), Y(s.price) + (s.kind === "high" ? -2 : 5));
      }
      ctx.textAlign = "left";
      for (const t of (scr.trades || []).slice(0, 2)) for (const [p, col] of [[t.entry, "#ffffff"], [t.stop, "#ef5a5a"], [t.take_profit, "#22c08a"]]) {
        if (p == null || p < mn || p > mx) continue;
        ctx.strokeStyle = col; ctx.setLineDash([2, 1.5]); ctx.lineWidth = 0.6; ctx.beginPath(); ctx.moveTo(2, Y(p)); ctx.lineTo(w - 2, Y(p)); ctx.stroke(); ctx.setLineDash([]);
      }
    }
    const r = v.read || {}, bias = (v.htf && v.htf.bias) || r.bias || "", last = ok(c).slice(-1)[0];
    ctx.fillStyle = "rgba(11,22,32,.75)"; ctx.fillRect(0, 0, w, hd + 1);
    ctx.font = `700 ${big ? 7.5 : 6}px system-ui`; ctx.fillStyle = "#e6f1fb";
    let x = 3;
    if (big) { circle(ctx, 6, hd / 2 + 0.5, 2.2, Math.floor(performance.now() / 700) % 2 ? "#ff5a5a" : "#a33"); x = 11; }
    ctx.fillText(scr.symbol, x, hd - 2.5); x += ctx.measureText(scr.symbol).width + 4;
    ctx.font = `${big ? 6.5 : 5.2}px system-ui`; ctx.fillStyle = "#9fb3c8";
    if (last != null) { const t = last >= 100 ? last.toFixed(1) : last.toFixed(last >= 10 ? 2 : 4); ctx.fillText(t, x, hd - 2.5); x += ctx.measureText(t).width + 4; }
    const bc = /bull|up|long/i.test(bias) ? "#22c08a" : /bear|down|short/i.test(bias) ? "#ef5a5a" : "#9fb3c8";
    ctx.fillStyle = bc; ctx.textAlign = "right"; ctx.fillText(String(bias || r.trend || "").toUpperCase(), w - 3, hd - 2.5); ctx.textAlign = "left";
    if (big && scr.why) { ctx.font = "5px system-ui"; ctx.fillStyle = "#7f96ad"; ctx.fillText(short(scr.why, 60), 3, h - 2.5); }
  }
  function drawLibraryBoard(w, h) {
    rrect(ctx, -3, -3, w + 6, h + 6, 2, "#7a5a3a"); ctx.fillStyle = "#2d4a3e"; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = "#f3f0e6"; ctx.font = "700 8px system-ui"; ctx.fillText("LEARNING CENTER", 5, 10);
    const nx = sim.windows.find(x => x.e > sim.clock);
    if (nx) {
      ctx.font = "6px system-ui"; ctx.fillStyle = "#cfe0d6"; ctx.textAlign = "right";
      ctx.fillText(nx.s <= sim.clock ? `${nx.session} ${nx.kind} now` : `next: ${nx.session} ${nx.kind} ${fmtTime(nx.s)}`, w - 5, 10); ctx.textAlign = "left";
    }
    ctx.font = "6.5px system-ui";
    let y = 20;
    const m = sim.boards.memo;
    if (m) {
      ctx.fillStyle = "#ffe9a8"; ctx.fillText(`Desk memo${m.session ? " · " + m.session : ""}`, 5, y); y += 8;
      ctx.fillStyle = "#e9efe9"; wrap(ctx, m.text, w - 10, 3).forEach(l => { ctx.fillText(l, 5, y); y += 7.5; });
    }
    for (const n of sim.boards.notes.slice(0, m ? 1 : 4)) { if (y > h - 3) break; ctx.fillStyle = "#cfe0d6"; ctx.fillText(short(n.title, 44), 5, y); y += 7.5; }
    if (!m && !sim.boards.notes.length) { ctx.fillStyle = "#cfe0d6"; ctx.fillText("Notes appear after each session's study hour.", 5, y); }
  }
  function roomLabel(x, y, text) {
    const [px, py] = iso(x, y); ctx.font = "700 10px system-ui"; const w = ctx.measureText(text).width + 14;
    rrect(ctx, px - w / 2, py - 8, w, 16, 8, "rgba(255,255,255,.8)");
    ctx.fillStyle = "#3a3a3a"; ctx.textAlign = "center"; ctx.fillText(text, px, py + 3.5); ctx.textAlign = "left";
  }
  function drawFloor() {
    box(ctx, 0, 0, -0.32, W, D, 0.32, "#a88259", null);
    for (let i = 0; i < W; i++) for (let j = 0; j < D; j++) {
      const odd = (i + j) % 2;
      flat(ctx, i, j, 1, 1, j < FLOOR ? (odd ? "#cfae84" : "#caa87d") : i < 9 ? (odd ? "#b99872" : "#b4936c") : (odd ? "#d9d0c2" : "#d3cabb"), 0);
      const a = iso(i, j + 0.5), b = iso(i + 1, j + 0.5);
      ctx.strokeStyle = "rgba(120,85,50,.12)"; ctx.lineWidth = 0.6; ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    }
    flat(ctx, 7.5, 1.4, 4.4, 3.0, "#7e6a9e"); flat(ctx, 7.75, 1.65, 3.9, 2.5, "#8d79ad");
    flat(ctx, 10.8, 4.8, 5.6, 4.5, "#5d8a80"); flat(ctx, 11.05, 5.05, 5.1, 4.0, "#6a988d");
    flat(ctx, 1.15, 7.2, 2.4, 2.4, "#c78b5c");
    flat(ctx, 1.7, 14.3, 5.9, 5.4, "#5f7896"); flat(ctx, 1.95, 14.55, 5.4, 4.9, "#6c86a6");
    flat(ctx, 10.1, 14.65, 2.8, 1.35, "#c9784e"); flat(ctx, 13.9, 16.9, 2.9, 1.5, "#8064a2");
    roomLabel(4.8, 20.45, "LEARNING CENTER"); roomLabel(12, 20.45, "LOUNGE");
  }
  function drawBubble(a, now) {
    const b = a.bubble;
    if (!b || now > b.until || !a.screen) return;
    const age = now - b.from, alpha = Math.min(1, age / 160, (b.until - now) / 250);
    ctx.save(); ctx.globalAlpha = alpha; ctx.font = "11.5px system-ui";
    const lines = wrap(ctx, b.text, 176, 5), name = a.meta.name;
    ctx.font = "700 10px system-ui";
    const w = Math.max(70, ctx.measureText(name).width, ...lines.map(l => (ctx.font = "11.5px system-ui", ctx.measureText(l).width))) + 16;
    const h = 20 + lines.length * 14, [sx, top] = a.screen;
    let x = sx - w / 2, y = top - h - 8 - (1 - Math.min(1, age / 160)) * 4;
    x = clamp(x, view.minX + 4, view.maxX - w - 4); y = Math.max(view.minY + 4, y);
    const edge = b.tone === "bad" ? "#d03b3b" : b.tone === "good" ? "#0ca30c" : b.tone === "warn" ? "#e8a400" : sim.color(a.id);
    ctx.shadowColor = "rgba(0,0,0,.18)"; ctx.shadowBlur = 8; ctx.shadowOffsetY = 2;
    rrect(ctx, x, y, w, h, 8, "#ffffff"); ctx.shadowColor = "transparent";
    poly(ctx, [[clamp(sx, x + 12, x + w - 12) - 6, y + h - 0.5], [clamp(sx, x + 12, x + w - 12) + 6, y + h - 0.5], [sx, y + h + 7]], "#ffffff");
    ctx.fillStyle = edge; ctx.fillRect(x, y + 6, 3, h - 12);
    ctx.fillStyle = sim.color(a.id); ctx.font = "700 10px system-ui"; ctx.fillText(name, x + 9, y + 13);
    ctx.fillStyle = "#1b1b1b"; ctx.font = "11.5px system-ui";
    lines.forEach((l, i) => ctx.fillText(l, x + 9, y + 28 + i * 14));
    ctx.restore();
  }
  function drawName(a) {
    if (!a.screen) return;
    const [sx, , fy] = a.screen, sel = sim.selected === a.id || sim.hover === a.id;
    if ((!sim.names || (a.scene && a.scene.debate && a.target !== a.home)) && !sel) return;
    ctx.font = (sel ? "700 " : "600 ") + "9.5px system-ui";
    const t = a.meta.name, w = ctx.measureText(t).width + 10;
    rrect(ctx, sx - w / 2, fy + 6, w, 14, 7, sel ? sim.color(a.id) : "rgba(255,255,255,.88)");
    ctx.fillStyle = sel ? "#fff" : "#2a2a2a"; ctx.textAlign = "center"; ctx.fillText(t, sx, fy + 16.5); ctx.textAlign = "left";
  }

  let last = performance.now();
  function frame(now) {
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    if (!sim.data) return requestAnimationFrame(frame);
    // clock
    if (sim.live) sim.clock = Date.now();
    else if (sim.playing) {
      sim.clock = Math.min(sim.end, sim.clock + dt * 1000 * sim.speed);
      if (sim.clock >= sim.end) { sim.playing = false; renderControls(); }
    }
    const running = sim.live || sim.playing;
    while (sim.ptr < sim.tasks.length && sim.tasks[sim.ptr].ms <= sim.clock) { const t = sim.tasks[sim.ptr++]; sim.lastTs = t.ms; enqueue(t); }
    if (running) {
      updateHomes(false);
      startable();
      for (const sc of [...sim.active]) runScene(sc, dt);
      idle(now);
      for (const a of Object.values(sim.agents)) a.update(dt);
    }
    // layout
    const dpr = window.devicePixelRatio || 1, cw = canvas.clientWidth, ch = canvas.clientHeight;
    if (canvas.width !== Math.round(cw * dpr) || canvas.height !== Math.round(ch * dpr)) { canvas.width = Math.round(cw * dpr); canvas.height = Math.round(ch * dpr); }
    const minX = iso(0, D)[0] - 20, maxX = iso(W, 0)[0] + 20, minY = iso(0, 0, WALL)[1] - 60, maxY = iso(W, D)[1] + 30;
    const fit = Math.min(cw / (maxX - minX), ch / (maxY - minY)), s = fit * sim.zoom;
    if (sim.follow && sim.selected && sim.zoom > 1 && sim.agents[sim.selected]) {
      const [ax, ay] = iso(sim.agents[sim.selected].x, sim.agents[sim.selected].y, 0.7), cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
      sim.pan[0] += ((cx - ax) - sim.pan[0]) * Math.min(1, dt * 3); sim.pan[1] += ((cy - ay) - sim.pan[1]) * Math.min(1, dt * 3);
    }
    view = {s, ox: cw / 2 - ((minX + maxX) / 2 - sim.pan[0]) * s, oy: ch / 2 - ((minY + maxY) / 2 - sim.pan[1]) * s};
    view.minX = -view.ox / s; view.maxX = (cw - view.ox) / s; view.minY = -view.oy / s;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, cw, ch);
    ctx.setTransform(dpr * s, 0, 0, dpr * s, dpr * view.ox, dpr * view.oy);
    const d = new Date(sim.clock), hour = d.getHours() + d.getMinutes() / 60;
    drawWalls(hour, now); drawFloor();
    const list = ITEMS.map(it => ({key: it.key, draw: () => it.draw(ctx)}));
    for (const a of Object.values(sim.agents)) list.push({key: a.x + a.y + 0.02, draw: () => a.draw(ctx, now, sim.selected === a.id)});
    list.sort((p, q) => p.key - q.key).forEach(it => it.draw());
    const dark = darkness(hour);
    if (dark > 0) {
      ctx.fillStyle = `rgba(12,18,48,${dark})`;
      poly(ctx, [iso(0, D, -0.32), iso(0, D, WALL), iso(0, -0.22, WALL), iso(W, -0.22, WALL), iso(W, -0.22, 0), iso(W, D, -0.32)], `rgba(12,18,48,${dark})`);
      ctx.save(); ctx.globalCompositeOperation = "lighter";
      const lamps = Object.keys(DESKS).map(id => [DESKS[id].x + (DESKS[id].w || 2) / 2, DESKS[id].y + 0.4])
        .concat([[13.5, 7], [16, 10.4], [1.4, 8.4], [3.5, 15.8], [5.5, 18.8], [11.5, 15.3], [15, 17.6], [2.7, 1.5]]);
      for (const [lx, ly] of lamps) {
        const [gx, gy] = iso(lx, ly, 0.9), g = ctx.createRadialGradient(gx, gy, 2, gx, gy, 60);
        g.addColorStop(0, `rgba(255,200,120,${dark * 0.55})`); g.addColorStop(1, "rgba(255,200,120,0)");
        ctx.fillStyle = g; ctx.fillRect(gx - 60, gy - 60, 120, 120);
      }
      ctx.restore();
    }
    for (const a of Object.values(sim.agents)) drawName(a);
    for (const a of Object.values(sim.agents)) drawBubble(a, now);
    sim.floaters = sim.floaters.filter(f => now - f.t0 < 2200);
    for (const f of sim.floaters) {
      const p = (now - f.t0) / 2200;
      ctx.save(); ctx.globalAlpha = 1 - p * p; ctx.font = `800 ${f.size}px system-ui`; ctx.textAlign = "center";
      ctx.lineWidth = 3; ctx.strokeStyle = "#fff"; ctx.strokeText(f.text, f.x, f.y - p * 30); ctx.fillStyle = f.color; ctx.fillText(f.text, f.x, f.y - p * 30);
      ctx.restore();
    }
    // HUD
    $(".sim-time").textContent = fmtTime(sim.clock);
    const range = $(".sim-range"); if (document.activeElement !== range) range.value = sim.clock;
    if (now - (sim.whoAt || 0) > 500) { sim.whoAt = now; updateDoing(); }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);

  return {
    setData,
    select(id) { sim.selected = id; if (id) sim.follow = true; renderWho(); },
    setScreens(s) { sim.screens = s; },
    refreshColors() { if (sim.data) for (const a of sim.data.agents) sim.colors[a.id] = css("--" + a.color) || "#888888"; },
    _sim: sim,
  };
}
window.OfficeSim = {create};
})();
