// Number of clusters per distance threshold of the facet's tree; click to set the threshold.
import { useEffect, useRef } from "react";
import type { Facet } from "../api";
import { thresholdRange } from "../lib/model";

export function ThresholdCurve({ F, threshold, onPick }: { F: Facet; threshold: number; onPick: (t: number) => void }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [lo, hi] = thresholdRange(F);
  const L = 30, R = 6, T = 6, B = 16;

  useEffect(() => {
    const c = ref.current!, ctx = c.getContext("2d")!, dpr = window.devicePixelRatio || 1;
    const w = c.clientWidth, h = c.clientHeight, css = getComputedStyle(c);
    c.width = w * dpr; c.height = h * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const hs = F.heights, n = hs.length + 1;
    const X = (t: number) => L + ((w - L - R) * (t - lo)) / (hi - lo);
    const Y = (k: number) => T + (h - T - B) * (1 - Math.log(k) / Math.log(n));
    ctx.clearRect(0, 0, w, h);
    ctx.strokeStyle = css.getPropertyValue("--line"); ctx.fillStyle = css.getPropertyValue("--muted");
    ctx.font = "10px Inter, system-ui, sans-serif"; ctx.lineWidth = 1;
    for (const k of [1, 10, 100, 1000].filter(k => k <= n)) {
      ctx.beginPath(); ctx.moveTo(L, Y(k)); ctx.lineTo(w - R, Y(k)); ctx.stroke(); ctx.fillText(String(k), 4, Y(k) + 3);
    }
    for (let j = 0; j <= 4; j++) { const v = lo + ((hi - lo) * j) / 4; ctx.fillText(v.toFixed(2), Math.min(X(v) - 8, w - 24), h - 3); }
    // Merge i (sorted by distance) takes the count from n - i to n - i - 1 clusters.
    ctx.strokeStyle = css.getPropertyValue("--accent"); ctx.lineWidth = 1.5; ctx.beginPath();
    const first = hs.findIndex(t => t >= lo);
    ctx.moveTo(L, Y(n - first));
    for (let i = first; i < hs.length; i++) { ctx.lineTo(X(hs[i]), Y(n - i)); ctx.lineTo(X(hs[i]), Y(Math.max(n - i - 1, 1))); }
    ctx.stroke();
    ctx.strokeStyle = css.getPropertyValue("--ink"); ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(X(threshold), T); ctx.lineTo(X(threshold), h - B); ctx.stroke(); ctx.setLineDash([]);
  }, [F, threshold, lo, hi]);

  return (
    <canvas ref={ref} className="curve" aria-label="Clusters per distance threshold"
      onClick={e => {
        const w = e.currentTarget.clientWidth;
        onPick(lo + ((hi - lo) * (e.nativeEvent.offsetX - L)) / (w - L - R));
      }} />
  );
}
