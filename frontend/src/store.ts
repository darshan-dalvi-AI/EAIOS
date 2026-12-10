import { create } from "zustand";
import { clearSession, readSession, saveSession } from "./lib/session";
import type { AppId, FeedEvent, PresenceUser, Rect, SessionUser, Win } from "./types";

const SIZES: Record<AppId, { w: number; h: number }> = {
  chat: { w: 860, h: 600 },
  knowledge: { w: 900, h: 620 },
  agents: { w: 940, h: 620 },
  graph: { w: 960, h: 640 },
  automations: { w: 980, h: 640 },
  traces: { w: 940, h: 620 },
  sql: { w: 900, h: 600 },
  search: { w: 880, h: 620 },
  tasks: { w: 980, h: 620 },
  notes: { w: 920, h: 620 },
  learn: { w: 860, h: 620 },
  write: { w: 960, h: 640 },
  analytics: { w: 920, h: 640 },
  dashboards: { w: 960, h: 660 },
  studio: { w: 940, h: 640 },
  connectors: { w: 900, h: 600 },
  meeting: { w: 900, h: 620 },
  video: { w: 980, h: 660 },
  admin: { w: 880, h: 600 },
  code: { w: 1020, h: 660 },
  terminal: { w: 660, h: 440 },
  settings: { w: 680, h: 540 },
};

function spawnRect(id: AppId, index: number): Rect {
  const { w, h } = SIZES[id];
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const width = Math.min(w, vw - 40);
  const height = Math.min(h, vh - 140);
  return {
    x: Math.max(16, (vw - width) / 2 + ((index % 5) - 2) * 34),
    y: Math.max(46, (vh - height - 70) / 2 + (index % 4) * 26),
    w: width,
    h: height,
  };
}

export type Theme = "dark" | "light";

interface OSStore {
  phase: "landing" | "boot" | "restoring" | "login" | "desktop";
  setPhase: (p: OSStore["phase"]) => void;
  theme: Theme;
  setTheme: (t: Theme) => void;

  /** A newer build has been downloaded and is waiting to take over — see
   *  lib/updates.ts. Drives the update prompt; never reloads on its own. */
  updateReady: boolean;
  setUpdateReady: (v: boolean) => void;

  user: SessionUser | null;
  token: string | null;
  orgName: string | null;
  /** True when this account is a platform owner (PLATFORM_OWNER_EMAILS on the
   *  server) — unlocks the Workspaces console for managing every tenant. */
  isOwner: boolean;
  /** Industry profile applied to this workspace ("" = never asked). */
  industry: string;
  setIndustry: (i: string) => void;
  /** False while a password signup still has to enter its emailed code. */
  emailVerified: boolean;
  /** This workspace is a throwaway sandbox: real to use, deleted afterwards. */
  demo: boolean;
  demoExpiresIn: number | null;
  live: boolean;
  setLive: (b: boolean) => void;
  login: (u: SessionUser, token: string | null, orgName?: string | null, isOwner?: boolean, industry?: string, emailVerified?: boolean, demo?: boolean, demoExpiresIn?: number | null) => void;
  logout: () => void;

  windows: Win[];
  topZ: number;
  spawned: number;
  open: (id: AppId) => void;
  close: (id: AppId) => void;
  focus: (id: AppId) => void;
  minimize: (id: AppId) => void;
  toggleMax: (id: AppId) => void;
  setRect: (id: AppId, rect: Rect) => void;
  reclampWindows: () => void;

  paletteOpen: boolean;
  setPalette: (b: boolean) => void;
  agentBusy: boolean;
  setAgentBusy: (b: boolean) => void;
  chatDraft: string;
  knowledgeQuery: string;
  setKnowledgeQuery: (q: string) => void;
  setChatDraft: (s: string) => void;
  /** Files picked outside Knowledge (the phone launcher's Upload / Scan) and
   *  handed over for upload; Knowledge takes them as soon as it mounts. */
  pendingUploads: File[];
  setPendingUploads: (f: File[]) => void;

  /* realtime (live mode) */
  wsConnected: boolean;
  setWsConnected: (b: boolean) => void;
  online: PresenceUser[];
  setOnline: (u: PresenceUser[]) => void;
  liveFeed: FeedEvent[];
  pushFeed: (e: Omit<FeedEvent, "id" | "time">) => void;

  /* incoming video call (WebRTC ring) */
  ring: { id: string; name: string; hue: number; roster?: { id: string; name: string; hue: number }[] } | null;
  setRing: (r: OSStore["ring"]) => void;
}

const savedTheme = ((): Theme => {
  try {
    return localStorage.getItem("eaios-theme") === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
})();
document.documentElement.dataset.theme = savedTheme;

/** The phone's status bar takes the app's colour (theme-color), so it should
 *  follow light/dark rather than stay a black strip over a light app. */
function paintStatusBar(theme: Theme): void {
  try {
    document.querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", theme === "light" ? "#eef1f8" : "#05070f");
  } catch { /* no DOM (tests) */ }
}
paintStatusBar(savedTheme);

/** True when this is the installed app rather than a browser visit.
 *
 *  The display mode is ground truth and is checked FIRST, because the ?app=1
 *  hint turned out to be actively dangerous on its own.
 *
 *  ?app=1 comes from the manifest's start_url, so it is present when the
 *  installed app launches — but it is just a query string, and query strings
 *  end up in history, bookmarks, shared links and, fatally, in the address
 *  bar's autocomplete. On Android, typing "k-os" into Chrome offers back the
 *  ?app=1 URL visited earlier; tapping it opened an ordinary tab that believed
 *  it was the installed app and went straight to sign-in. The landing page
 *  became unreachable from that phone — the front door hidden behind a stale
 *  autocomplete entry.
 *
 *  `(display-mode: browser)` matches only in a real browser tab and in no
 *  installed window, which makes it the exact discriminator: whatever the URL
 *  claims, a tab is a tab. ?app=1 then survives only as the fallback it was
 *  meant to be, for the odd browser that launches a PWA without reporting a
 *  standalone display mode.
 *
 *  iOS Safari home-screen apps historically report neither and set
 *  navigator.standalone instead. */
export function isInstalledApp(): boolean {
  try {
    if (window.matchMedia?.("(display-mode: browser)").matches) return false;
    if (window.matchMedia?.("(display-mode: standalone)").matches) return true;
    if (window.matchMedia?.("(display-mode: minimal-ui)").matches) return true;
    if (window.matchMedia?.("(display-mode: fullscreen)").matches) return true;
    if (window.matchMedia?.("(display-mode: window-controls-overlay)").matches) return true;
    if ((navigator as Navigator & { standalone?: boolean }).standalone === true) return true;
    return new URLSearchParams(location.search).get("app") === "1";
  } catch {
    return false;
  }
}

/** Take ?app=1 back out of the address bar when it is demonstrably a lie.
 *
 *  Without this the bad autocomplete entry is self-perpetuating: every visit
 *  to the ?app=1 URL in a tab re-records it, so it keeps being offered. Only
 *  runs in a browser tab — the installed app keeps its start_url untouched. */
function scrubStaleAppParam(): void {
  try {
    if (!window.matchMedia?.("(display-mode: browser)").matches) return;
    const url = new URL(location.href);
    if (url.searchParams.get("app") !== "1") return;
    url.searchParams.delete("app");
    history.replaceState(null, "", url.pathname + url.search + url.hash);
  } catch {
    /* replaceState can throw in exotic embedding contexts; cosmetic either way */
  }
}
scrubStaleAppParam();

/** Where the app opens.
 *
 *  The two entry points are answering different questions, so they open in
 *  different places:
 *
 *  - The URL in a browser is the front door for people who have never seen
 *    this. It ALWAYS opens the landing page, stored session or not. Restoring
 *    a session here used to hijack the link — sending anyone who had signed in
 *    on that browser straight past the pitch into a desktop, which is exactly
 *    wrong when the link is being handed to someone to look at.
 *  - The installed app is for someone already convinced. It skips the pitch:
 *    straight to sign-in, or straight to the desktop once a stored session is
 *    verified (see App.tsx).
 *
 *  A signed-in browser visitor is not made to log in again — the session is
 *  still in storage, and the landing page's CTA becomes "Open your workspace",
 *  which moves to "restoring". One click, not one password. */
const initialPhase: OSStore["phase"] = isInstalledApp()
  ? (readSession() ? "restoring" : "login")       // verify the stored token first
  : "landing";

export const useOS = create<OSStore>((set, get) => ({
  phase: initialPhase,
  setPhase: (phase) => set({ phase }),
  theme: savedTheme,
  setTheme: (theme) => {
    document.documentElement.dataset.theme = theme;
    paintStatusBar(theme);
    try {
      localStorage.setItem("eaios-theme", theme);
    } catch {
      /* private mode */
    }
    set({ theme });
  },

  updateReady: false,
  setUpdateReady: (updateReady) => set({ updateReady }),

  user: null,
  token: null,
  orgName: null,
  isOwner: false,
  industry: "",
  setIndustry: (industry) => {
    // The dock and starter content follow the industry, so a stored session
    // that lags behind would reopen on the wrong set of apps.
    const stored = readSession();
    if (stored) saveSession({ ...stored, industry });
    set({ industry });
  },
  emailVerified: true,
  demo: false,
  demoExpiresIn: null,
  live: false,
  setLive: (live) => set({ live }),
  login: (user, token, orgName = null, isOwner = false, industry = "", emailVerified = true,
         demo = false, demoExpiresIn = null) => {
    // Remember real sessions so the next launch opens straight on the desktop.
    // Demo sessions are deliberately excluded: they expire on a timer, so
    // restoring one would resurrect a dead workspace instead of offering a
    // fresh demo.
    // A null token means demo-mode-without-a-backend; there is nothing to
    // restore with, so there is nothing worth storing.
    if (!demo && token) saveSession({ token, user, orgName, isOwner, industry });
    set({ user, token, orgName, isOwner, industry, emailVerified, demo, demoExpiresIn, phase: "desktop" });
  },
  logout: () => {
    clearSession();
    set({ user: null, token: null, orgName: null, isOwner: false, industry: "", emailVerified: true, demo: false, demoExpiresIn: null, windows: [], phase: "login" });
  },

  windows: [],
  topZ: 100,
  spawned: 0,
  open: (id) => {
    const { windows, topZ, spawned } = get();
    const existing = windows.find((w) => w.id === id);
    if (existing) {
      set({
        topZ: topZ + 1,
        windows: windows.map((w) => (w.id === id ? { ...w, minimized: false, z: topZ + 1 } : w)),
      });
      return;
    }
    set({
      topZ: topZ + 1,
      spawned: spawned + 1,
      windows: [...windows, { id, rect: spawnRect(id, spawned), z: topZ + 1, minimized: false, maximized: false }],
    });
  },
  close: (id) => set((s) => ({ windows: s.windows.filter((w) => w.id !== id) })),
  focus: (id) =>
    set((s) => ({
      topZ: s.topZ + 1,
      windows: s.windows.map((w) => (w.id === id ? { ...w, z: s.topZ + 1 } : w)),
    })),
  minimize: (id) => set((s) => ({ windows: s.windows.map((w) => (w.id === id ? { ...w, minimized: true } : w)) })),
  toggleMax: (id) =>
    set((s) => ({
      topZ: s.topZ + 1,
      windows: s.windows.map((w) => {
        if (w.id !== id) return w;
        if (w.maximized) return { ...w, maximized: false, rect: w.prevRect ?? w.rect, z: s.topZ + 1 };
        return {
          ...w,
          maximized: true,
          prevRect: w.rect,
          z: s.topZ + 1,
          rect: { x: 0, y: 34, w: window.innerWidth, h: window.innerHeight - 34 },
        };
      }),
    })),
  setRect: (id, rect) => set((s) => ({ windows: s.windows.map((w) => (w.id === id ? { ...w, rect } : w)) })),

  // After a viewport change (resize, phone rotation) an open window can be left
  // wider than the screen or pushed off the edge, with no way to drag it back.
  // Re-clamp every window into the new bounds; a maximized one just re-fills.
  reclampWindows: () => set((s) => {
    const vw = window.innerWidth, vh = window.innerHeight;
    const minW = Math.min(420, vw - 24);
    const minH = Math.min(280, vh - 80);
    return {
      windows: s.windows.map((w) => {
        if (w.maximized) return { ...w, rect: { x: 0, y: 34, w: vw, h: vh - 34 } };
        const width = Math.min(w.rect.w, vw - 24);
        const height = Math.min(w.rect.h, vh - 80);
        return {
          ...w,
          rect: {
            w: Math.max(minW, width),
            h: Math.max(minH, height),
            x: Math.min(Math.max(12, w.rect.x), Math.max(12, vw - width - 12)),
            y: Math.min(Math.max(34, w.rect.y), Math.max(34, vh - height - 12)),
          },
        };
      }),
    };
  }),

  paletteOpen: false,
  setPalette: (paletteOpen) => set({ paletteOpen }),
  agentBusy: false,
  setAgentBusy: (agentBusy) => set({ agentBusy }),
  chatDraft: "",
  setChatDraft: (chatDraft) => set({ chatDraft }),
  knowledgeQuery: "",
  setKnowledgeQuery: (knowledgeQuery) => set({ knowledgeQuery }),
  pendingUploads: [],
  setPendingUploads: (pendingUploads) => set({ pendingUploads }),

  wsConnected: false,
  setWsConnected: (wsConnected) => set({ wsConnected }),
  online: [],
  setOnline: (online) => set({ online }),
  liveFeed: [],
  pushFeed: (e) =>
    set((s) => ({
      liveFeed: [
        {
          ...e,
          id: Date.now() + Math.random(),
          time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }),
        },
        ...s.liveFeed,
      ].slice(0, 40),
    })),

  ring: null,
  setRing: (ring) => set({ ring }),
}));
