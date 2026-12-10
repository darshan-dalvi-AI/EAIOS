/* A document's main ideas as a left-to-right mind map: the document at the
   root, its sections as branches, key terms as leaves. Pure SVG — no diagram
   library — and downloadable as an .svg file. */
import { Download, Loader2, Network, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { apiMindMap, type MindNode } from "../lib/api";

const ROW = 30;
const X0 = 16, X1 = 250, X2 = 520;

function clip(s: string, n: number) { return s.length > n ? s.slice(0, n - 1) + "…" : s; }
function boxW(s: string, max: number) { return Math.min(max, 18 + clip(s, 30).length * 6.7); }

export default function MindMapView({ docId, onClose }: { docId: string; onClose: () => void }) {
  const [data, setData] = useState<{ title: string; engine: string; root: MindNode } | null>(null);
  const [err, setErr] = useState("");
  const svgRef = useRef<SVGSVGElement | null>(null);

  useEffect(() => {
    apiMindMap(docId).then(setData).catch((e) => setErr(e instanceof Error ? e.message : "Couldn't build a mind map."));
  }, [docId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  function download() {
    if (!svgRef.current || !data) return;
    const xml = new XMLSerializer().serializeToString(svgRef.current);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([xml], { type: "image/svg+xml" }));
    a.download = `${data.title.replace(/[^\w-]+/g, "_").slice(0, 60)}-mindmap.svg`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  // Layout: each branch takes as many rows as it has leaves (at least one).
  let layout: { height: number; root: { y: number }; branches: { node: MindNode; y: number; hue: number; leaves: { node: MindNode; y: number }[] }[] } | null = null;
  if (data) {
    const branches = data.root.children ?? [];
    let row = 0;
    const out = branches.map((b, i) => {
      const leaves = b.children ?? [];
      const rows = Math.max(1, leaves.length);
      const top = row;
      row += rows + 0.6;
      return {
        node: b, hue: (i * 47 + 180) % 360,
        y: 20 + (top + (rows - 1) / 2) * ROW,
        leaves: leaves.map((l, k) => ({ node: l, y: 20 + (top + k) * ROW })),
      };
    });
    const height = Math.max(160, 40 + row * ROW);
    layout = { height, root: { y: height / 2 - 4 }, branches: out };
  }

  // Portalled to <body>: app windows are transformed (draggable), which would
  // otherwise trap this fixed overlay inside the Knowledge window.
  return createPortal(
    <div className="up-backdrop" role="dialog" aria-modal="true" aria-label="Mind map"
         onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="up" style={{ maxWidth: 860, width: "94vw" }} data-testid="mindmap">
        <button className="up-x" onClick={onClose} aria-label="Close"><X size={15} /></button>
        <header className="up-head">
          <span className="up-badge"><Network size={13} /> mind map</span>
          <h2 style={{ fontSize: 17 }}>{data?.title ?? "Building…"}</h2>
        </header>
        {err && <div className="form-error" role="alert">{err}</div>}
        {!data && !err && <p className="faint"><Loader2 size={13} className="spin" /> Reading the document…</p>}
        {layout && data && (
          <>
            <div style={{ overflow: "auto", maxHeight: "62vh", borderRadius: 12, border: "1px solid var(--hairline)" }}>
              <svg ref={svgRef} xmlns="http://www.w3.org/2000/svg" width={800} height={layout.height}
                   viewBox={`0 0 800 ${layout.height}`} style={{ display: "block", background: "#0b1020" }}
                   fontFamily="system-ui, -apple-system, Segoe UI, sans-serif">
                {layout.branches.map((b, i) => {
                  const rootW = boxW(data.root.topic, 200);
                  const bw = boxW(b.node.topic, 230);
                  return (
                    <g key={i}>
                      <path d={`M ${X0 + rootW} ${layout!.root.y + 14} C ${X0 + rootW + 60} ${layout!.root.y + 14}, ${X1 - 60} ${b.y + 12}, ${X1} ${b.y + 12}`}
                            stroke={`hsl(${b.hue} 70% 60%)`} strokeWidth={2} fill="none" opacity={0.75} />
                      {b.leaves.map((l, k) => (
                        <path key={k} d={`M ${X1 + bw} ${b.y + 12} C ${X1 + bw + 40} ${b.y + 12}, ${X2 - 40} ${l.y + 11}, ${X2} ${l.y + 11}`}
                              stroke={`hsl(${b.hue} 60% 55%)`} strokeWidth={1.4} fill="none" opacity={0.55} />
                      ))}
                      <rect x={X1} y={b.y} width={bw} height={24} rx={12} fill={`hsl(${b.hue} 55% 22%)`} stroke={`hsl(${b.hue} 70% 60%)`} />
                      <text x={X1 + 10} y={b.y + 16} fontSize={12} fontWeight={600} fill={`hsl(${b.hue} 85% 85%)`}>
                        <title>{b.node.topic}</title>{clip(b.node.topic, 32)}
                      </text>
                      {b.leaves.map((l, k) => {
                        const lw = boxW(l.node.topic, 260);
                        return (
                          <g key={k}>
                            <rect x={X2} y={l.y} width={lw} height={22} rx={11} fill="rgba(255,255,255,.04)" stroke={`hsl(${b.hue} 50% 45%)`} />
                            <text x={X2 + 9} y={l.y + 15} fontSize={11} fill="#cbd5e1"><title>{l.node.topic}</title>{clip(l.node.topic, 36)}</text>
                          </g>
                        );
                      })}
                    </g>
                  );
                })}
                <rect x={X0} y={layout.root.y} width={boxW(data.root.topic, 200)} height={28} rx={14} fill="#22d3ee" />
                <text x={X0 + 10} y={layout.root.y + 19} fontSize={12.5} fontWeight={700} fill="#0b1020">
                  <title>{data.root.topic}</title>{clip(data.root.topic, 28)}
                </text>
              </svg>
            </div>
            <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 10 }}>
              <span className="faint" style={{ fontSize: 11 }}>
                {data.engine === "ai" ? "Main ideas picked by the AI model from this document." : "Built from the document's sections and most frequent terms."}
              </span>
              <button className="btn sm" style={{ marginLeft: "auto" }} onClick={download}><Download size={12} /> Download SVG</button>
            </div>
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}
