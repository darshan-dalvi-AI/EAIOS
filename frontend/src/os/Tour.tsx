/* First-run guided tour — spotlight overlay that walks new users through the
   OS. Shows once (localStorage flag); replay from Settings → "Replay tour". */
import { useEffect, useState } from "react";

type Step = { target: string; title: string; text: string };

const STEPS: Step[] = [
  { target: "", title: "Welcome to K-OS 👋", text: "Your knowledge operating system. This 30-second tour shows you around — you can skip any time." },
  { target: '[aria-label="Open AI Chat"]', title: "The dock", text: "Every app lives here — Chat, Knowledge, Search, Dashboards, Video calls and more. Click an icon to open it as a window." },
  { target: ".window .app-toolbar", title: "AI Chat", text: "Ask anything about your company knowledge. Answers come back with citations, a confidence score, and the plan of AI agents that ran." },
  { target: "#agent-select", title: "Route picker", text: "Let the planner choose an agent automatically — or route a question to a specific one, including agents you build in Agent Studio." },
  { target: '[aria-label="Open Knowledge"]', title: "Add your knowledge", text: "Upload PDFs, Word files or spreadsheets — or open Connectors to sync Gmail, Drive or a whole website into the knowledge base." },
  { target: ".mb-right", title: "System tray", text: "Theme toggle, notifications, presence and search live up here. Press Ctrl+K anywhere for the command palette. Enjoy!" },
];

/** The phone has no dock, windows or menu bar — its tour shows what it has. */
export const PHONE_STEPS: Step[] = [
  { target: "", title: "Welcome to K-OS 👋", text: "Your company's knowledge, in your pocket. Four quick tips — skip any time." },
  { target: '[data-tour="m-nav"]', title: "Your everyday apps", text: "Chat, Knowledge, Tasks and Notes are one tap away. Your phone's back button always brings you home." },
  { target: '[data-tour="m-orb"]', title: "The Orb", text: "Tap it to ask the AI anything, upload a file, scan a page with your camera, or open any of the 22 apps." },
  { target: '[data-tour="m-account"]', title: "You", text: "Notifications, light or dark mode, settings, installing the app and signing out live here. Enjoy!" },
];

export default function Tour({ onDone, steps = STEPS }: { onDone: () => void; steps?: Step[] }) {
  const STEPS_ = steps;
  const [i, setI] = useState(0);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const step = STEPS_[i];

  useEffect(() => {
    if (!step.target) { setRect(null); return; }
    const el = document.querySelector(step.target);
    if (!el) { setRect(null); return; }
    const r = el.getBoundingClientRect();
    setRect(r);
  }, [i, step.target]);

  const next = () => (i + 1 < STEPS_.length ? setI(i + 1) : onDone());

  const vw = window.innerWidth, vh = window.innerHeight;
  const narrow = vw < 520;
  const card: React.CSSProperties = rect
    ? narrow
      // Phone: full-width card, above the target when it sits low on screen.
      ? { position: "fixed", zIndex: 100001, left: 12, right: 12,
          ...(rect.top > vh / 2 ? { bottom: vh - rect.top + 16 } : { top: rect.bottom + 16 }) }
      : { position: "fixed", zIndex: 100001, maxWidth: 320,
          top: Math.min(Math.max(rect.bottom + 14, 60), vh - 190),
          left: Math.min(Math.max(rect.left - 40, 14), vw - 340) }
    : { position: "fixed", zIndex: 100001, maxWidth: narrow ? "calc(100vw - 24px)" : 360, width: narrow ? "calc(100vw - 24px)" : undefined,
        top: "50%", left: "50%", transform: "translate(-50%,-50%)" };

  return (
    <div className="tour-overlay" role="dialog" aria-label="Guided tour">
      {rect && (
        <div className="tour-spot" style={{ top: rect.top - 8, left: rect.left - 8, width: rect.width + 16, height: rect.height + 16 }} />
      )}
      <div className="tour-card" style={card}>
        <span className="pill info" style={{ marginBottom: 8 }}>{i + 1} / {STEPS_.length}</span>
        <h3 style={{ margin: "0 0 6px", fontSize: 15 }}>{step.title}</h3>
        <p style={{ margin: 0, fontSize: 12.5, lineHeight: 1.55, color: "var(--text-dim)" }}>{step.text}</p>
        <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
          <button className="btn primary sm" onClick={next} data-tour-next>{i + 1 < STEPS_.length ? "Next" : "Finish"}</button>
          <button className="btn sm" onClick={onDone}>Skip tour</button>
        </div>
      </div>
    </div>
  );
}
