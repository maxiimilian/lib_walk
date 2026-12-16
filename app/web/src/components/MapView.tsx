// The paper map: each facet's 2-D UMAP layout, drawn on a canvas with cluster shading, zoom and pan.
import { useEffect, useMemo, useRef } from "react";
import { useShallow } from "zustand/react/shallow";
import { groupLabel, llmName } from "../lib/clusterNames";
import { EXCLUDED, HIDDEN, pointColor, type Model } from "../lib/model";
import { addPicked, back, newPapers, openCluster, openPaper, showAll, togglePicked, togglePickedMany, useModel, useStore } from "../store";
import { T, fmt } from "../text";

// Marks papers new in this bundle: a star, as a dot looks like one more paper. Radius 6.5, centered at 0, 0.
const STAR = "M" + Array.from({ length: 10 }, (_, k) => {
  const r = k % 2 ? 2.8 : 6.5, a = (k * Math.PI) / 5;
  return `${(r * Math.sin(a)).toFixed(2)} ${(-r * Math.cos(a)).toFixed(2)}`;
}).join("L") + "Z";
const TITLE_LIMIT = 120;   // paper titles appear once at most this many papers are in view
const SHADE_ALPHA = 0.2;
const DIM_ALPHA = 0.12;

type View = { x: number; y: number; scale: number };

/** How many papers are marked as new; switches their stars on the map. Nothing while there are none. */
function NewToggle() {
  const s = useStore(useShallow(s => ({ n: newPapers(s).length, on: s.markNew, name: s.inbox.name })));
  if (!s.n) return null;
  return (
    <button className={`new-btn${s.on ? " on" : ""}`} aria-pressed={s.on} title={fmt(T.new.title, { name: s.name })} onClick={() => useStore.setState({ markNew: !s.on })}>
      <svg viewBox="-7 -7 14 14" aria-hidden="true"><path d={STAR} /></svg>{fmt(T.new.toggle, { n: s.n })}
    </button>
  );
}

export function MapView() {
  const m = useModel();
  const st = useStore(useShallow(s => ({
    D: s.D, gravity: s.gravity, selected: s.selected, partner: s.partner, results: s.results, focus: s.focus,
    hoverCluster: s.hoverCluster, legendCat: s.legendCat, view: s.view, llmNames: s.llmNames, mode: s.mode, project: s.project, bookmark: s.bookmark, markNew: s.markNew, inbox: s.inbox,
    picked: s.picked,
  })));
  const wrapRef = useRef<HTMLDivElement>(null), canvasRef = useRef<HTMLCanvasElement>(null), tipRef = useRef<HTMLDivElement>(null);

  // Cluster gravity: move each clustered paper part of the way toward its cluster center.
  const pos = useMemo(() => {
    if (!m) return null;
    const g = st.gravity, n = m.F.ids.length, out = new Float64Array(2 * n);
    for (let i = 0; i < n; i++) {
      const k = m.labels[i], [x, y] = m.F.xy[i];
      if (k < 0 || g === 0) { out[2 * i] = x; out[2 * i + 1] = y; continue; }
      const c = m.clusters[k];
      out[2 * i] = x + g * (c.cx - x); out[2 * i + 1] = y + g * (c.cy - y);
    }
    return out;
  }, [m, st.gravity]);
  const matches = useMemo(() => {
    if (!m || !st.results?.length) return null;  // no matches leaves the map as it is
    return new Set(st.results.flatMap(r => { const i = m.F.row.get(r.id); return i === undefined ? [] : [i]; }));
  }, [m, st.results]);

  // Everything the drawing and the event handlers read, kept current on every render.
  const live = useRef({ m, pos, matches, st });
  live.current = { m, pos, matches, st };
  const R = useRef({
    view: { x: 0, y: 0, scale: 1 } as View, W: 0, H: 0, hover: -1, hoverLabel: -1, fullScale: 1, fullFor: null as unknown,
    boxes: [] as { k: number; box: number[] }[], target: null as View | null, frame: 0, pending: false,
    request: { rows: null as number[] | null, closeUp: undefined as boolean | undefined },  // the last view request
    lasso: null as number[] | null,  // the box drawn with Shift+drag: x0, y0, x1, y1 on screen
    draw: () => {}, fit: (_ids: number[] | null, _closeUp?: boolean, _animate?: boolean) => {}, zoomBy: (_f: number) => {},
  });

  useEffect(() => {
    const canvas = canvasRef.current!, wrap = wrapRef.current!, tip = tipRef.current!, ctx = canvas.getContext("2d")!;
    const shade = document.createElement("canvas"), sctx = shade.getContext("2d")!;
    const S = R.current;
    const toScreen = (x: number, y: number) => [(x - S.view.x) * S.view.scale + S.W / 2, S.H / 2 - (y - S.view.y) * S.view.scale];
    const toWorld = (sx: number, sy: number) => [S.view.x + (sx - S.W / 2) / S.view.scale, S.view.y - (sy - S.H / 2) / S.view.scale];
    const css = (name: string) => getComputedStyle(wrap).getPropertyValue(name).trim();

    function boundsOf(rows: number[]) {
      const p = live.current.pos!;
      let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
      rows.forEach(i => { const x = p[2 * i], y = p[2 * i + 1]; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); });
      return [x0, x1, y0, y1];
    }
    /** Screen space the panels leave free on the left and right of the map. */
    function freeArea() {
      const m = wrap.getBoundingClientRect();
      let left = 0, right = 0;
      const lp = wrap.parentElement?.querySelector(".panel-left")?.getBoundingClientRect();
      if (lp && lp.width < m.width * 0.6) left = lp.right - m.left;
      for (const p of wrap.parentElement?.querySelectorAll(".right-col .panel") ?? []) {
        const b = p.getBoundingClientRect();
        if (b.width < m.width * 0.6) right = Math.max(right, m.right - b.left);
      }
      return S.W - left - right > 200 ? { left, right } : { left: 0, right: 0 };
    }
    function viewFor([x0, x1, y0, y1]: number[], free = freeArea()): View {
      const dx = Math.max(x1 - x0, 1e-3), dy = Math.max(y1 - y0, 1e-3);
      const scale = 0.85 * Math.min((S.W - free.left - free.right) / dx, S.H / dy);
      // Center the papers in the free space between the panels.
      return { x: (x0 + x1) / 2 - (free.left - free.right) / (2 * scale), y: (y0 + y1) / 2, scale };
    }
    function updateFullScale(m: Model) {
      if (S.fullFor === m.F || !S.W) return;
      S.fullScale = viewFor(boundsOf(m.F.ids.map((_, i) => i)), { left: 0, right: 0 }).scale;
      S.fullFor = m.F;
    }
    function animateTo(v: View) {
      const from = { ...S.view }, t0 = performance.now(), T = 350;
      cancelAnimationFrame(S.frame);
      S.target = v;
      // Land on the target even if the browser throttles animation frames (e.g. a background tab).
      setTimeout(() => { if (S.target === v) { cancelAnimationFrame(S.frame); S.view = v; S.target = null; draw(); } }, T + 100);
      const step = () => {
        if (S.target !== v) return;
        const u = Math.min((performance.now() - t0) / T, 1), e = u < 0.5 ? 2 * u * u : 1 - (-2 * u + 2) ** 2 / 2;
        const ls = Math.log(from.scale) + e * (Math.log(v.scale) - Math.log(from.scale));
        S.view = { x: from.x + e * (v.x - from.x), y: from.y + e * (v.y - from.y), scale: Math.exp(ls) };
        render();
        if (u < 1) S.frame = requestAnimationFrame(step); else S.target = null;
      };
      S.frame = requestAnimationFrame(step);
    }
    /** Show these rows (null: the open group); closeUp zooms in on a single paper. */
    S.fit = (rows, closeUp = false, animate = true) => {
      const { m, pos } = live.current;
      if (!m || !pos || !S.W) return;
      updateFullScale(m);
      let v: View;
      if (rows === null) {
        const all = m.F.ids.map((_, i) => i), shown = all.filter(i => m.labels[i] >= -1);
        v = viewFor(boundsOf(shown.length ? shown : all));
      } else if (closeUp && rows.length === 1) {
        const scale = Math.max(S.view.scale, 6 * S.fullScale), free = freeArea();
        v = { x: pos[2 * rows[0]] - (free.left - free.right) / (2 * scale), y: pos[2 * rows[0] + 1], scale };
      } else {
        v = viewFor(boundsOf(rows));
        v.scale = Math.min(v.scale, 8 * S.fullScale);
      }
      if (animate) animateTo(v); else { S.view = v; draw(); }
    };

    S.zoomBy = f => animateTo({ ...S.view, scale: S.view.scale * f });

    function draw() {
      if (S.pending) return;
      S.pending = true;
      requestAnimationFrame(() => { S.pending = false; render(); });
    }
    S.draw = draw;

    function halo(text: string, x: number, y: number, ink: string, bg: string) {
      ctx.lineWidth = 3.5; ctx.strokeStyle = bg; ctx.strokeText(text, x, y);
      ctx.fillStyle = ink; ctx.fillText(text, x, y);
    }
    function ring(i: number, rad: number, col: string, lw: number) {
      const p = live.current.pos!, [sx, sy] = toScreen(p[2 * i], p[2 * i + 1]);
      ctx.strokeStyle = col; ctx.lineWidth = lw; ctx.beginPath(); ctx.arc(sx, sy, rad, 0, 2 * Math.PI); ctx.stroke();
    }

    /** Faded because something else is picked out: a focused group, search results, a legend category. */
    function faded(i: number) {
      const { m, matches, st } = live.current;
      return (st.focus >= 0 && m!.labels[i] !== st.focus) || (matches !== null && !matches.has(i))
        || (st.legendCat !== null && m!.cmp !== null && m!.cmp[i] !== st.legendCat);
    }

    function render() {
      const { m, pos, matches, st } = live.current;
      if (!m || !pos || !S.W) return;
      updateFullScale(m);
      const n = m.F.ids.length, zoom = S.view.scale / S.fullScale;
      const ink = css("--ink"), bg = css("--map"), muted = css("--muted"), panel = css("--panel");
      const rowOf = (id: string | null) => (id === null ? -1 : m.F.row.get(id) ?? -1);
      const selected = rowOf(st.selected), partner = rowOf(st.partner);
      ctx.clearRect(0, 0, S.W, S.H);

      // Cluster regions: disks around each clustered paper drawn opaque offscreen, then blended in once,
      // so that overlapping disks of one cluster do not darken.
      sctx.clearRect(0, 0, S.W, S.H);
      const shadeR = Math.min(Math.max(m.F.shadeRadius * S.view.scale, 7), 30);
      for (let i = 0; i < n; i++) {
        const k = m.labels[i];
        if (k < 0 || (st.focus >= 0 && k !== st.focus)) continue;
        const [sx, sy] = toScreen(pos[2 * i], pos[2 * i + 1]);
        if (sx < -shadeR || sy < -shadeR || sx > S.W + shadeR || sy > S.H + shadeR) continue;
        sctx.fillStyle = m.clusters[k].color; sctx.beginPath(); sctx.arc(sx, sy, shadeR, 0, 2 * Math.PI); sctx.fill();
      }
      ctx.globalAlpha = st.hoverCluster >= 0 ? SHADE_ALPHA * 0.6 : SHADE_ALPHA;
      ctx.drawImage(shade, 0, 0, S.W, S.H);
      ctx.globalAlpha = 1;

      // Papers, unclustered first so that clusters stay on top.
      const r = Math.min(3.5 + Math.log2(Math.max(zoom, 1)), 7);
      const visible: number[] = [];
      for (const pass of [0, 1]) {
        for (let i = 0; i < n; i++) {
          const k = m.labels[i];
          if (k === EXCLUDED || (pass === 0) !== (k < 0)) continue;
          const [sx, sy] = toScreen(pos[2 * i], pos[2 * i + 1]);
          if (sx < -10 || sy < -10 || sx > S.W + 10 || sy > S.H + 10) continue;
          if (k === HIDDEN) {  // context outside the open group
            ctx.globalAlpha = 0.08; ctx.fillStyle = muted;
            ctx.beginPath(); ctx.arc(sx, sy, r * 0.8, 0, 2 * Math.PI); ctx.fill();
            continue;
          }
          visible.push(i);
          const dim = faded(i) || (st.hoverCluster >= 0 && k !== st.hoverCluster);
          ctx.globalAlpha = dim ? DIM_ALPHA : 1;
          ctx.fillStyle = pointColor(m, i); ctx.strokeStyle = bg; ctx.lineWidth = 1;
          ctx.beginPath(); ctx.arc(sx, sy, r, 0, 2 * Math.PI); ctx.fill(); ctx.stroke();
        }
      }
      ctx.globalAlpha = 1;
      if (matches) for (const i of matches) if (m.labels[i] >= -1) ring(i, r + 3, ink, 1.5);
      // The highlighted project and bookmark list: a ring each in its own color, without dimming the rest, so they
      // combine with a search. A paper in both has the bookmark's around the project's.
      const proj = st.project?.ids, marked = st.bookmark?.ids;
      for (const [ids, color] of [[proj, "--accent"], [marked, "--bookmark"]] as const) {
        const col = css(color);
        ids?.forEach(id => {
          const i = m.F.row.get(id);
          if (i !== undefined && m.labels[i] >= -1) ring(i, ids === marked && proj?.has(id) ? r + 4.5 : r + 2, col, 2.5);
        });
      }
      // New papers (the Zotero inbox): a star at the upper right, so it combines with every ring and coloring.
      if (st.markNew) {
        ctx.fillStyle = css("--new"); ctx.strokeStyle = bg; ctx.lineWidth = 3; ctx.lineJoin = "round";
        const star = new Path2D(STAR);
        for (const i of visible) {
          if (!st.inbox.ids.has(m.F.ids[i])) continue;
          const [sx, sy] = toScreen(pos[2 * i], pos[2 * i + 1]);
          ctx.save(); ctx.translate(sx + r, sy - r); ctx.stroke(star); ctx.fill(star); ctx.restore();
        }
      }
      // Selected papers: an outer ring of their own color.
      const picked = new Set(st.picked.flatMap(id => { const i = m.F.row.get(id); return i !== undefined && m.labels[i] >= -1 ? [i] : []; }));
      if (picked.size) {
        const pick = css("--pick");
        picked.forEach(i => ring(i, r + (marked?.has(m.F.ids[i]) && proj?.has(m.F.ids[i]) ? 7.5 : 5.5), pick, 2));
      }
      if (selected >= 0 && partner >= 0) {
        const [ax, ay] = toScreen(pos[2 * selected], pos[2 * selected + 1]), [bx, by] = toScreen(pos[2 * partner], pos[2 * partner + 1]);
        ctx.setLineDash([6, 4]); ctx.strokeStyle = ink; ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke(); ctx.setLineDash([]);
        ring(partner, r + 4, ink, 2.5);
      }
      if (selected >= 0) ring(selected, r + 4, ink, 2.5);
      if (S.hover >= 0) ring(S.hover, r + 3, muted, 1.5);

      // Paper titles once few enough papers are in view.
      const inView = visible.filter(i => {
        const [sx, sy] = toScreen(pos[2 * i], pos[2 * i + 1]);
        return sx >= 0 && sy >= 0 && sx <= S.W && sy <= S.H && !(st.focus >= 0 && m.labels[i] !== st.focus);
      });
      const taken: number[][] = [];
      const free = (b: number[]) => !taken.some(t => b[0] < t[2] && b[2] > t[0] && b[1] < t[3] && b[3] > t[1]);

      // Cluster names at their centers, as pills that open the cluster; the largest first.
      ctx.font = "600 12px Inter, system-ui, sans-serif"; ctx.textBaseline = "middle"; ctx.textAlign = "left";
      S.boxes = [];
      for (const c of m.clusters) {
        if (st.focus >= 0 && c.k !== st.focus) continue;
        let x = 0, y = 0;
        c.members.forEach(i => { x += pos[2 * i]; y += pos[2 * i + 1]; });
        const [sx, sy] = toScreen(x / c.members.length, y / c.members.length);
        const name = llmName(m, c) ?? c.short;  // st.llmNames re-renders the map when names arrive
        const text = name.length > 34 ? name.slice(0, 32) + "…" : name;
        const w = ctx.measureText(text).width + 22, box = [sx - w / 2, sy - 10, sx + w / 2, sy + 10];
        if (!free(box)) continue;
        taken.push(box);
        S.boxes.push({ k: c.k, box });
        const hot = S.hoverLabel === c.k || st.hoverCluster === c.k;
        ctx.globalAlpha = st.hoverCluster >= 0 && st.hoverCluster !== c.k ? 0.35 : 1;
        ctx.fillStyle = panel; ctx.strokeStyle = c.color; ctx.lineWidth = hot ? 2.5 : 1.5;
        ctx.beginPath(); ctx.roundRect(box[0], box[1], w, 20, 10); ctx.fill(); ctx.stroke();
        ctx.fillStyle = c.color; ctx.beginPath(); ctx.arc(box[0] + 9, sy, 3.5, 0, 2 * Math.PI); ctx.fill();
        ctx.fillStyle = ink; ctx.fillText(text, box[0] + 16, sy + 0.5);
      }
      ctx.globalAlpha = 1;
      if (inView.length <= TITLE_LIMIT) {
        // While search results, the assistant's papers or a legend category are picked out, only they get titles
        // (and the open paper, its partner and the selected papers).
        const legend = st.legendCat !== null && m.cmp !== null;
        const titled = matches === null && !legend ? inView : inView.filter(i =>
          i === selected || i === partner || picked.has(i) || ((matches === null || matches.has(i)) && (!legend || m.cmp![i] === st.legendCat)));
        ctx.font = "11.5px Inter, system-ui, sans-serif";
        for (const i of titled) {
          const [sx, sy] = toScreen(pos[2 * i], pos[2 * i + 1]);
          const t = live.current.st.D!.papers[m.F.ids[i]].title, label = t.length > 48 ? t.slice(0, 46) + "…" : t;
          const w = ctx.measureText(label).width, box = [sx + r + 4, sy - 7, sx + r + 4 + w, sy + 7];
          if (!free(box)) continue;
          taken.push(box);
          halo(label, box[0], sy, ink, bg);
        }
      }
      if (S.lasso) {
        const [x0, y0, x1, y1] = S.lasso, pick = css("--pick");
        ctx.fillStyle = pick; ctx.strokeStyle = pick; ctx.lineWidth = 1.5;
        ctx.globalAlpha = 0.1; ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
        ctx.globalAlpha = 1; ctx.strokeRect(x0, y0, x1 - x0, y1 - y0);
      }
    }

    // ---------- pointer: hover, click, drag, pinch, wheel ----------
    const local = (e: { clientX: number; clientY: number }) => {
      const b = canvas.getBoundingClientRect();
      return [e.clientX - b.left, e.clientY - b.top];
    };
    function nearest(mx: number, my: number, radius: number) {
      const { m, pos } = live.current;
      if (!m || !pos) return -1;
      let best = -1, bd = radius * radius;
      for (let i = 0; i < m.F.ids.length; i++) {
        if (m.labels[i] < -1) continue;  // outside the open group, or a hidden item type
        const [sx, sy] = toScreen(pos[2 * i], pos[2 * i + 1]), d = (sx - mx) ** 2 + (sy - my) ** 2;
        if (d < bd) { bd = d; best = i; }
      }
      return best;
    }
    const labelAt = (mx: number, my: number) => S.boxes.find(({ box }) => mx >= box[0] && mx <= box[2] && my >= box[1] && my <= box[3])?.k ?? -1;
    function showTip(i: number, mx: number, my: number) {
      const { m, st } = live.current;
      if (i < 0 || !m) { tip.hidden = true; return; }
      const p = st.D!.papers[m.F.ids[i]], k = m.labels[i];
      const parts = [p.byline, k >= 0 ? groupLabel(m, m.clusters[k]) : ""];
      if (m.cmp && m.cmp[i] >= 0) parts.push(m.cmpCats[m.cmp[i]].short);
      tip.replaceChildren(Object.assign(document.createElement("b"), { textContent: p.title }),
        Object.assign(document.createElement("span"), { textContent: parts.filter(Boolean).join(" · ") }));
      tip.hidden = false;
      const tw = tip.offsetWidth, th = tip.offsetHeight;
      tip.style.left = `${mx + 14 + tw > S.W ? mx - tw - 14 : mx + 14}px`;
      tip.style.top = `${Math.min(my + 14, S.H - th - 4)}px`;
    }
    function zoomAt(mx: number, my: number, factor: number) {
      const [wx, wy] = toWorld(mx, my);
      S.view.scale *= factor;
      S.view.x = wx - (mx - S.W / 2) / S.view.scale;
      S.view.y = wy + (my - S.H / 2) / S.view.scale;
      draw();
    }
    const pointers = new Map<number, number[]>();
    let drag: { moved: boolean; x0: number; y0: number; closes: boolean } | null = null, pinch = 0;
    /** A click on the empty map goes up a level, after a moment in which a double click can still follow (it zooms in). */
    let upTimer = 0;
    const upSoon = () => {
      const { focus, path } = useStore.getState();
      if (focus >= 0 || path.length) upTimer = window.setTimeout(back, 250);
    };
    /** Selects the papers in the box, without those faded because a search, a group, or a category is picked out. */
    function selectBox([x0, y0, x1, y1]: number[]) {
      const { m, pos } = live.current;
      if (!m || !pos) return;
      const [l, rt, t, b] = [Math.min(x0, x1), Math.max(x0, x1), Math.min(y0, y1), Math.max(y0, y1)];
      addPicked(m.F.ids.filter((_, i) => {
        if (m.labels[i] < -1 || faded(i)) return false;
        const [sx, sy] = toScreen(pos[2 * i], pos[2 * i + 1]);
        return sx >= l && sx <= rt && sy >= t && sy <= b;
      }));
    }
    const spread = () => { const [a, b] = [...pointers.values()]; return Math.hypot(a[0] - b[0], a[1] - b[1]); };

    function down(e: PointerEvent) {
      canvas.setPointerCapture(e.pointerId);
      S.target = null;
      clearTimeout(upTimer);
      pointers.set(e.pointerId, local(e));
      if (pointers.size === 1) {
        // This press also closes an open menu or explanation; then that is all the click does on the empty map.
        drag = { moved: false, x0: e.clientX, y0: e.clientY, closes: !!document.querySelector(".types-pop, .help-pop") };
        const [x, y] = local(e);
        S.lasso = e.shiftKey && e.button === 0 ? [x, y, x, y] : null;
      } else if (pointers.size === 2) { S.lasso = null; pinch = spread(); if (drag) drag.moved = true; }
      tip.hidden = true;
    }
    function move(e: PointerEvent) {
      const [mx, my] = local(e);
      const prev = pointers.get(e.pointerId);
      if (prev) {
        pointers.set(e.pointerId, [mx, my]);
        if (pointers.size === 2 && pinch) {
          const d = spread(), [a, b] = [...pointers.values()];
          zoomAt((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, d / pinch);
          pinch = d;
        } else if (drag) {
          if (Math.abs(e.clientX - drag.x0) + Math.abs(e.clientY - drag.y0) > 4) drag.moved = true;
          if (drag.moved && S.lasso) {
            S.lasso = [S.lasso[0], S.lasso[1], mx, my];
            draw();
          } else if (drag.moved) {
            S.view.x -= (mx - prev[0]) / S.view.scale; S.view.y += (my - prev[1]) / S.view.scale;
            draw();
          }
        }
        return;
      }
      if (e.pointerType !== "mouse") return;
      const label = labelAt(mx, my), hover = label >= 0 ? -1 : nearest(mx, my, 10);
      canvas.style.cursor = e.shiftKey ? "crosshair" : label >= 0 || hover >= 0 ? "pointer" : "grab";
      if (label !== S.hoverLabel || hover !== S.hover) { S.hoverLabel = label; S.hover = hover; draw(); }
      showTip(hover, mx, my);
    }
    function up(e: PointerEvent) {
      pointers.delete(e.pointerId);
      if (pointers.size === 1) { pinch = 0; return; }
      if (pointers.size) return;
      const box = S.lasso;
      if (box) { S.lasso = null; draw(); }
      if (e.type === "pointercancel") { drag = null; pinch = 0; return; }
      if (drag?.moved && box) selectBox(box);
      if (drag && !drag.moved) {
        const [mx, my] = local(e), { m } = live.current, add = e.metaKey || e.ctrlKey;  // Cmd/Ctrl+click selects
        const label = labelAt(mx, my);
        if (label >= 0 && m) {
          if (add) togglePickedMany(m.clusters.find(c => c.k === label)!.members.map(i => m.F.ids[i]));
          else openCluster(label);
        } else {
          const i = nearest(mx, my, e.pointerType === "mouse" ? 10 : 18);
          if (i >= 0 && m) { if (add) togglePicked(m.F.ids[i]); else openPaper(m.F.ids[i]); }
          else if (!add && !e.shiftKey && e.button === 0 && !drag.closes) upSoon();
        }
      }
      drag = null; pinch = 0;
    }
    function leave() {
      if (S.hover >= 0 || S.hoverLabel >= 0) { S.hover = -1; S.hoverLabel = -1; draw(); }
      tip.hidden = true;
    }
    function wheel(e: WheelEvent) {
      e.preventDefault();
      S.target = null;
      const [mx, my] = local(e);
      zoomAt(mx, my, Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0015)));
    }
    function dblclick(e: MouseEvent) {
      clearTimeout(upTimer);
      const [mx, my] = local(e), [wx, wy] = toWorld(mx, my);
      animateTo({ x: wx, y: wy, scale: S.view.scale * 2.5 });
    }
    // On a Mac, Ctrl+click is a right click; it selects here instead of opening the context menu.
    const menu = (e: MouseEvent) => { if (e.ctrlKey) e.preventDefault(); };
    // Shift+drag would also extend the page's text selection.
    const press = (e: MouseEvent) => { if (e.shiftKey) e.preventDefault(); };
    function resize() {
      const b = wrap.getBoundingClientRect(), dpr = window.devicePixelRatio || 1, first = !S.W;
      S.W = b.width; S.H = b.height;
      for (const c of [canvas, shade]) { c.width = S.W * dpr; c.height = S.H * dpr; }
      canvas.style.width = `${S.W}px`; canvas.style.height = `${S.H}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); sctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      // The first size comes after the first view request (e.g. Show on map from the topic list): apply it now.
      if (first) S.fit(S.request.rows, S.request.closeUp, false); else draw();
    }
    const ro = new ResizeObserver(resize);
    ro.observe(wrap);
    const scheme = matchMedia("(prefers-color-scheme: dark)");
    scheme.addEventListener("change", draw);
    canvas.addEventListener("pointerdown", down);
    canvas.addEventListener("pointermove", move);
    canvas.addEventListener("pointerup", up);
    canvas.addEventListener("pointercancel", up);
    canvas.addEventListener("pointerleave", leave);
    canvas.addEventListener("wheel", wheel, { passive: false });
    canvas.addEventListener("dblclick", dblclick);
    canvas.addEventListener("contextmenu", menu);
    canvas.addEventListener("mousedown", press);
    return () => {
      clearTimeout(upTimer);
      ro.disconnect();
      scheme.removeEventListener("change", draw);
      canvas.removeEventListener("pointerdown", down);
      canvas.removeEventListener("pointermove", move);
      canvas.removeEventListener("pointerup", up);
      canvas.removeEventListener("pointercancel", up);
      canvas.removeEventListener("pointerleave", leave);
      canvas.removeEventListener("wheel", wheel);
      canvas.removeEventListener("dblclick", dblclick);
      canvas.removeEventListener("contextmenu", menu);
      canvas.removeEventListener("mousedown", press);
    };
  }, []);

  useEffect(() => { R.current.draw(); });
  const fitFor = useRef<unknown>(null);  // the layout the view was last fitted to
  useEffect(() => {
    const { m } = live.current;
    if (!m) return;
    const rows = st.view.ids?.flatMap(id => { const i = m.F.row.get(id); return i === undefined ? [] : [i]; }) ?? null;
    // A new facet has a new layout: jump to it, since gliding from the old view would move every point across the screen.
    const animate = fitFor.current === null || fitFor.current === m.F;
    fitFor.current = m.F;
    R.current.request = { rows: rows && rows.length ? rows : null, closeUp: st.view.closeUp };
    if (R.current.W) R.current.fit(R.current.request.rows, st.view.closeUp, animate);
  }, [st.view]);

  return (
    <div className="map" ref={wrapRef}>
      <canvas ref={canvasRef} aria-label={T.map.canvas} />
      <div className="tip" ref={tipRef} hidden />
      <NewToggle />
      <div className="zoom">
        <button onClick={() => R.current.zoomBy(1.8)} aria-label={T.map.zoom_in} title={T.map.zoom_in}>+</button>
        <button onClick={() => R.current.zoomBy(1 / 1.8)} aria-label={T.map.zoom_out} title={T.map.zoom_out}>−</button>
        <button onClick={showAll} aria-label={T.map.show_all} title={T.map.show_all_title}>⤢</button>
      </div>
    </div>
  );
}
