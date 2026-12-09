import { useRef, useState } from "react";
import { useGSAP } from "@gsap/react";
import { ensureGsapRegistered, gsap, prefersReducedMotion } from "../animations/gsapConfig";
import { usePageMotion } from "../animations/usePageMotion";
import { useMicroInteractions } from "../animations/useMicroInteractions";
import { loginDemoUser, loginUser, registerUser } from "../api";
import { UI_LANGUAGES, useI18n } from "../i18n";

export default function Login({ onAuthSuccess }) {
  const { uiLang, setUiLang, t } = useI18n();
  const pageRef = useRef(null);
  const orbOneRef = useRef(null);
  const orbTwoRef = useRef(null);
  const [mode, setMode] = useState("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  usePageMotion(pageRef, [uiLang]);
  useMicroInteractions(pageRef, [uiLang, mode]);

  useGSAP(
    () => {
      ensureGsapRegistered();
      if (prefersReducedMotion()) return;
      if (orbOneRef.current) {
        gsap.to(orbOneRef.current, {
          x: 24,
          y: -18,
          duration: 6,
          repeat: -1,
          yoyo: true,
          ease: "sine.inOut",
        });
      }
      if (orbTwoRef.current) {
        gsap.to(orbTwoRef.current, {
          x: -20,
          y: 22,
          duration: 7.5,
          repeat: -1,
          yoyo: true,
          ease: "sine.inOut",
        });
      }
    },
    { scope: pageRef }
  );

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res =
        mode === "register"
          ? await registerUser(name.trim(), email.trim(), password)
          : await loginUser(email.trim(), password);
      onAuthSuccess?.(res);
    } catch (err) {
      setError(err.message || "Authentication failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDemoLogin() {
    setError("");
    setBusy(true);
    try {
      const res = await loginDemoUser();
      onAuthSuccess?.(res);
    } catch (err) {
      setError(err.message || "Demo login failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      ref={pageRef}
      className="relative overflow-hidden min-h-screen bg-gradient-to-br from-care-navy via-slate-900 to-teal-950 flex flex-col justify-center px-4 py-10"
    >
      <div
        ref={orbOneRef}
        aria-hidden="true"
        className="pointer-events-none absolute -top-24 -left-24 h-80 w-80 rounded-full bg-teal-400/15 blur-3xl"
      />
      <div
        ref={orbTwoRef}
        aria-hidden="true"
        className="pointer-events-none absolute -bottom-24 -right-24 h-96 w-96 rounded-full bg-amber-400/10 blur-3xl"
      />

      <div className="relative max-w-md w-full mx-auto space-y-5">
        <div className="flex items-center justify-between text-white">
          <div className="flex items-center gap-3">
            <div className="h-11 w-11 rounded-2xl bg-care-teal flex items-center justify-center font-extrabold text-xl border border-teal-300 shadow-lg">
              N
            </div>
            <div>
              <h1 data-gsap="hero-title" key={`brand-${uiLang}`} className="text-2xl font-extrabold tracking-tight">
                Nivaaran
              </h1>
              <p data-gsap="hero-sub" className="text-xs text-teal-200 font-semibold">
                Caregiver &amp; Elderly Medicine Hub
              </p>
            </div>
          </div>

          <div className="flex gap-1 bg-white/10 p-1 rounded-xl">
            {UI_LANGUAGES.map((l) => (
              <button
                key={l.code}
                type="button"
                onClick={() => setUiLang(l.code)}
                className={`px-2 py-1 rounded-lg text-xs font-extrabold ${
                  uiLang === l.code ? "bg-white text-care-navy" : "text-slate-200 hover:bg-white/10"
                }`}
              >
                {l.short}
              </button>
            ))}
          </div>
        </div>

        <div
          data-gsap="tilt-card"
          data-tilt-max="2.2"
          className="bg-white rounded-3xl border-2 border-stone-200 p-6 sm:p-7 shadow-2xl space-y-5 card-hover-lift"
        >
          <div>
            <h2 data-gsap="hero-title" key={`title-${uiLang}`} className="text-2xl font-extrabold text-care-navy">
              {t("login_title")}
            </h2>
            <p data-gsap="hero-sub" className="text-sm text-slate-600 mt-1">
              {t("login_subtitle")}
            </p>
            <div data-gsap="stagger-group" className="mt-3 flex flex-wrap gap-1.5">
              {["12 Languages", "Vision Rx OCR", "Voice & Keypad", "Refill + SOS Alerts"].map((pill) => (
                <span
                  key={pill}
                  data-gsap="stagger-item"
                  className="px-2.5 py-0.5 rounded-full bg-care-sky border border-teal-300 text-[11px] font-extrabold text-care-navy"
                >
                  {pill}
                </span>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 p-1 rounded-2xl bg-stone-100 border border-stone-200">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError("");
              }}
              className={`py-2 rounded-xl text-sm font-extrabold ${
                mode === "login" ? "bg-care-navy text-white shadow" : "text-slate-700"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError("");
              }}
              className={`py-2 rounded-xl text-sm font-extrabold ${
                mode === "register" ? "bg-care-navy text-white shadow" : "text-slate-700"
              }`}
            >
              Create Account
            </button>
          </div>

          {error && (
            <div
              role="alert"
              className="p-3 rounded-xl bg-rose-100 border-2 border-rose-500 text-rose-950 text-sm font-bold"
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {mode === "register" && (
              <label className="block">
                <span className="block text-sm font-bold text-slate-800 mb-1">Caregiver Name</span>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g., Priya Sharma"
                  className="w-full rounded-xl border-2 border-stone-300 px-3.5 py-2.5 text-base"
                />
              </label>
            )}

            <label className="block">
              <span className="block text-sm font-bold text-slate-800 mb-1">Email Address</span>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="caregiver@example.com"
                className="w-full rounded-xl border-2 border-stone-300 px-3.5 py-2.5 text-base"
              />
            </label>

            <label className="block">
              <span className="block text-sm font-bold text-slate-800 mb-1">Password</span>
              <input
                type="password"
                required
                minLength={4}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Min 4 characters"
                className="w-full rounded-xl border-2 border-stone-300 px-3.5 py-2.5 text-base"
              />
            </label>

            <button
              type="submit"
              disabled={busy}
              data-gsap="magnetic"
              data-cursor="SIGN IN"
              className="w-full py-3.5 rounded-2xl bg-care-teal hover:bg-care-tealDark disabled:opacity-60 text-white font-extrabold text-base shadow-tactile"
            >
              {busy ? "Please wait..." : mode === "register" ? "Create Account & Enter" : "Sign In"}
            </button>
          </form>

          <div className="pt-3 border-t border-stone-200 space-y-2">
            <button
              type="button"
              disabled={busy}
              onClick={handleDemoLogin}
              data-gsap="magnetic"
              data-cursor="DEMO"
              className="w-full py-3 rounded-2xl bg-amber-300 hover:bg-amber-200 border-2 border-amber-400 text-slate-950 font-extrabold text-sm shadow-sm"
            >
              {t("demo_login")}
            </button>
            <p className="text-[11px] text-center text-slate-500">
              Demo credentials: <span className="font-mono">caregiver@careloop.app / careloop123</span>
            </p>
          </div>
        </div>
        <p className="text-center text-xs text-slate-300">{t("disclaimer")}</p>
      </div>
    </div>
  );
}
