import { ArrowLeft, ArrowRight, Eye, EyeOff, KeyRound, Loader2, Lock, Mail } from "lucide-react";
import { useState } from "react";
import { ApiError, apiForgotPassword, apiResetPassword, type Session } from "../lib/api";

/** Getting back in after forgetting a password.
 *
 *  Two ways to get a code — emailed, or handed over by a workspace admin —
 *  and one form to redeem it. When this deployment can't send mail, the
 *  screen says so up front instead of promising an email that never comes. */
export default function ForgotPassword({
  initialEmail, resetMode, onBack, onSignedIn,
}: {
  initialEmail: string;
  resetMode: "email" | "admin";
  onBack: () => void;
  onSignedIn: (s: Session) => void;
}) {
  const [step, setStep] = useState<"request" | "redeem">(resetMode === "admin" ? "redeem" : "request");
  const [email, setEmail] = useState(initialEmail);
  const [code, setCode] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  const emailOk = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email.trim());

  async function requestCode(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!emailOk) { setError("Enter the email address you sign in with."); return; }
    setBusy(true);
    try {
      const r = await apiForgotPassword(email.trim());
      setNote(r.detail);
      setStep("redeem");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't send a code. Try again in a moment.");
    } finally {
      setBusy(false);
    }
  }

  async function redeem(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!emailOk) { setError("Enter the email address you sign in with."); return; }
    if (code.trim().length < 6) { setError("Enter the code you received."); return; }
    if (pw.length < 8) { setError(`Your new password must be at least 8 characters — yours is ${pw.length}.`); return; }
    if (pw !== pw2) { setError("The two passwords don't match."); return; }
    setBusy(true);
    try {
      onSignedIn(await apiResetPassword(email.trim(), code.trim(), pw));
    } catch (err) {
      setError(err instanceof ApiError && err.status === 429
        ? "Too many attempts. Wait a few minutes, then try again."
        : err instanceof Error ? err.message : "Couldn't reset your password.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }} data-testid="forgot-password">
      <h1 className="login-title">{step === "request" ? "Reset your password" : "Choose a new password"}</h1>

      {step === "request" ? (
        <form onSubmit={requestCode} noValidate style={{ display: "contents" }}>
          <p className="faint" style={{ fontSize: 12.5, margin: 0, lineHeight: 1.5 }}>
            We'll email you a 6-digit code. It works for 30 minutes.
          </p>
          <label className="field">
            <Mail size={14} className="faint" aria-hidden />
            <input value={email} placeholder="you@company.com" aria-label="Email" autoComplete="username"
                   inputMode="email" autoFocus onChange={(e) => setEmail(e.target.value)} />
          </label>
          {error && <div className="form-error" role="alert">{error}</div>}
          <button className="btn primary" style={{ justifyContent: "center", padding: 10 }} disabled={busy}>
            {busy ? <><Loader2 size={14} className="spin" /> Sending…</> : <>Send reset code <ArrowRight size={15} /></>}
          </button>
          <button type="button" className="link-btn" style={{ fontSize: 12 }} onClick={() => { setError(""); setStep("redeem"); }}>
            I already have a code
          </button>
        </form>
      ) : (
        <form onSubmit={redeem} noValidate style={{ display: "contents" }}>
          {resetMode === "admin" && !note && (
            <p className="faint" style={{ fontSize: 12.5, margin: 0, lineHeight: 1.5 }}>
              Ask your workspace admin for a reset code — they can create one under
              <b> Admin → Users → Reset password</b>. Then enter it here.
            </p>
          )}
          {note && <p className="faint" style={{ fontSize: 12.5, margin: 0, lineHeight: 1.5 }}>{note}</p>}
          <label className="field">
            <Mail size={14} className="faint" aria-hidden />
            <input value={email} placeholder="you@company.com" aria-label="Email" autoComplete="username"
                   inputMode="email" onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label className="field">
            <KeyRound size={14} className="faint" aria-hidden />
            <input value={code} placeholder="Reset code" aria-label="Reset code" autoComplete="one-time-code"
                   autoFocus onChange={(e) => setCode(e.target.value)} data-testid="reset-code" />
          </label>
          <label className="field">
            <Lock size={14} className="faint" aria-hidden />
            <input type={show ? "text" : "password"} value={pw} placeholder="New password (8+ characters)"
                   aria-label="New password" autoComplete="new-password" onChange={(e) => setPw(e.target.value)} />
            <button type="button" className="peek" onClick={() => setShow((v) => !v)}
                    aria-label={show ? "Hide password" : "Show password"}>
              {show ? <EyeOff size={15} /> : <Eye size={15} />}
            </button>
          </label>
          <label className="field">
            <Lock size={14} className="faint" aria-hidden />
            <input type={show ? "text" : "password"} value={pw2} placeholder="Repeat new password"
                   aria-label="Repeat new password" autoComplete="new-password" onChange={(e) => setPw2(e.target.value)} />
          </label>
          {error && <div className="form-error" role="alert">{error}</div>}
          <button className="btn primary" style={{ justifyContent: "center", padding: 10 }} disabled={busy}>
            {busy ? <><Loader2 size={14} className="spin" /> Saving…</> : <>Set new password and sign in <ArrowRight size={15} /></>}
          </button>
          {resetMode === "email" && (
            <button type="button" className="link-btn" style={{ fontSize: 12 }}
                    onClick={() => { setError(""); setNote(""); setStep("request"); }}>
              Send me a new code
            </button>
          )}
        </form>
      )}

      <button type="button" className="link-btn" style={{ fontSize: 12, display: "inline-flex", gap: 4, alignItems: "center", justifyContent: "center" }}
              onClick={onBack}>
        <ArrowLeft size={12} /> Back to sign in
      </button>
    </div>
  );
}
