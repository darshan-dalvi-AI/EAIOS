/* Phone helpers for the mobile shell.

   K-OS on a phone is a different app, not a squeezed desktop: one screen at a
   time, a bottom navigation bar, bottom sheets instead of popovers, and the
   Android back button doing what people expect. These helpers are the bits of
   platform plumbing that make that work. */
import { useEffect, useState } from "react";

/** Portrait phones, and phones turned sideways (short + touch). A landscape
 *  phone is ~844px wide, so width alone would hand it the desktop. */
export const PHONE_QUERY = "(max-width: 740px), (max-height: 500px) and (pointer: coarse)";

export function isPhone(): boolean {
  try { return window.matchMedia?.(PHONE_QUERY).matches ?? false; } catch { return false; }
}

export function useIsPhone(): boolean {
  const [phone, setPhone] = useState(isPhone);
  useEffect(() => {
    const mq = window.matchMedia?.(PHONE_QUERY);
    if (!mq) return;
    const on = () => setPhone(mq.matches);
    on();
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, []);
  return phone;
}

/** A light tap on Android (ignored where vibration isn't available). */
export function haptic(ms = 7): void {
  try {
    // Chrome refuses (and logs an error) before the first real tap.
    const ua = (navigator as Navigator & { userActivation?: { hasBeenActive: boolean } }).userActivation;
    if (ua && !ua.hasBeenActive) return;
    navigator.vibrate?.(ms);
  } catch { /* not allowed — fine */ }
}

/* ── Hardware / gesture back button ───────────────────────────────────────
   In an installed app, Android's back button (or back swipe) walks browser
   history. With no history of our own, one press closed K-OS outright — from
   inside a sheet, from any app. Each closable layer (a sheet, a drawer, a
   non-home app) now pushes one history entry and registers what "back" means
   for it.

   Closing a layer from the UI does NOT call history.back(): that is async,
   and racing it against the next pushState can eat the wrong entry. The entry
   is marked dead instead; when back later lands on a dead entry it is skipped
   by stepping back once more, so one press always does one visible thing. */
type Entry = { id: number; onBack: () => void; dead: boolean };
const stack: Entry[] = [];
let seq = 0;
let listening = false;

function onPop() {
  const top = stack.pop();
  if (!top) return;                       // not ours — let the browser handle it
  if (top.dead) {
    history.back();                       // skip the stale entry
    return;
  }
  top.onBack();
}

/** Register a back handler. Returns release(): call it when the layer closes
 *  some other way, so a later back press doesn't try to close it again. */
export function pushBack(onBack: () => void): () => void {
  if (!listening) { window.addEventListener("popstate", onPop); listening = true; }
  const entry: Entry = { id: ++seq, onBack, dead: false };
  try { history.pushState({ kosBack: entry.id }, ""); } catch { /* sandboxed frame */ }
  stack.push(entry);
  return () => { entry.dead = true; };
}

/** Wire a layer's open state to the back button. */
export function useBackClose(open: boolean, close: () => void): void {
  useEffect(() => {
    if (!open) return;
    let closedByBack = false;
    const release = pushBack(() => { closedByBack = true; close(); });
    return () => { if (!closedByBack) release(); };
    // `close` is intentionally not a dependency: callers pass inline lambdas.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
}

/* ── On-screen keyboard ───────────────────────────────────────────────────
   When the keyboard opens the bottom navigation must get out of the way, or
   it sits between the chat box and the keys. The viewport meta asks Android
   to resize the layout (interactive-widget=resizes-content); iOS and older
   Chrome only shrink the *visual* viewport, so its height is published as
   --m-vh and the shell sizes itself to that. */
function isTextField(el: Element | null): boolean {
  if (!el) return false;
  const tag = el.tagName;
  if (tag === "TEXTAREA") return true;
  if (tag === "INPUT") {
    const t = (el as HTMLInputElement).type;
    return !["button", "checkbox", "radio", "range", "file", "submit", "reset", "color"].includes(t);
  }
  return (el as HTMLElement).isContentEditable === true;
}

export function useKeyboardOpen(): boolean {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let tallest = window.innerHeight;
    let width = window.innerWidth;
    const vv = window.visualViewport;
    const update = () => {
      if (window.innerWidth !== width) { width = window.innerWidth; tallest = 0; }   // rotated
      const h = Math.min(window.innerHeight, vv?.height ?? window.innerHeight);
      tallest = Math.max(tallest, window.innerHeight, vv?.height ?? 0);
      document.documentElement.style.setProperty("--m-vh", `${Math.round(h)}px`);
      setOpen(h < tallest * 0.78 && isTextField(document.activeElement));
    };
    update();
    const later = () => window.setTimeout(update, 60);
    window.addEventListener("resize", update);
    vv?.addEventListener("resize", update);
    window.addEventListener("focusin", later);
    window.addEventListener("focusout", later);
    return () => {
      window.removeEventListener("resize", update);
      vv?.removeEventListener("resize", update);
      window.removeEventListener("focusin", later);
      window.removeEventListener("focusout", later);
      document.documentElement.style.removeProperty("--m-vh");
    };
  }, []);
  return open;
}
