import { useRef, useState } from "react";
import { NavLink } from "react-router-dom";
import { useGSAP } from "@gsap/react";
import {
  ensureGsapRegistered,
  gsap,
  Observer,
  prefersReducedMotion,
} from "../animations/gsapConfig";
import { useMicroInteractions } from "../animations/useMicroInteractions";
import { UI_LANGUAGES, useI18n } from "../i18n";

function CareLoopMark() {
  return (
    <svg
      viewBox="0 0 40 40"
      className="h-10 w-10 shrink-0"
      fill="none"
      aria-hidden="true"
    >
      <rect width="40" height="40" rx="12" fill="#0B6E6E" />
      <path
        d="M12.5 21.5a7.5 7.5 0 0 1 13.7-4.2l2.1-2.1A10.5 10.5 0 0 0 9.5 21.5h3Z"
        fill="#D9F2EC"
      />
      <path
        d="M27.5 18.5a7.5 7.5 0 0 1-13.7 4.2l-2.1 2.1a10.5 10.5 0 0 0 18.8-6.3h-3Z"
        fill="#FCD34D"
      />
      <circle cx="20" cy="20" r="3.2" fill="#FFFFFF" />
    </svg>
  );
}

export default function Navbar({
  patientProfile,
  useMock,
  onToggleMock,
  fontScale,
  onCycleFontScale,
  authUser,
  onLogout,
}) {
  const { uiLang, setUiLang, t } = useI18n();
  const headerRef = useRef(null);
  const logoRef = useRef(null);
  const [scrolled, setScrolled] = useState(false);

  useMicroInteractions(headerRef, [uiLang]);

  useGSAP(
    () => {
      ensureGsapRegistered();
      if (prefersReducedMotion()) return undefined;

      if (logoRef.current) {
        gsap.fromTo(
          logoRef.current,
          { scale: 0.85, rotation: -8, opacity: 0 },
          {
            scale: 1,
            rotation: 0,
            opacity: 1,
            duration: 0.75,
            ease: "power3.out",
            clearProps: "transform,opacity",
          }
        );
      }

      const obs = Observer.create({
        type: "scroll",
        onChangeY: () => {
          setScrolled(window.scrollY > 14);
        },
      });
      return () => obs.kill();
    },
    { scope: headerRef }
  );
  const patientId = patientProfile?.patient_id;
  const patientName = patientProfile?.name;
  const patientPhone = patientProfile?.phone;

  const navItems = [
    { to: "/setup", label: t("nav_setup"), shortLabel: t("nav_setup"), step: "1" },
    { to: "/upload", label: t("nav_upload"), shortLabel: t("nav_upload"), step: "2" },
    { to: "/today", label: t("nav_today"), shortLabel: t("nav_today"), step: "3" },
    { to: "/dashboard", label: t("nav_dashboard"), shortLabel: t("nav_dashboard"), step: "4" },
    { to: "/refills", label: t("nav_refills"), shortLabel: t("nav_refills"), step: "5" },
  ];

  return (
    <>
      <header
        ref={headerRef}
        className={`sticky top-0 z-40 bg-care-navy/95 backdrop-blur-md text-white border-b-4 border-care-teal transition-shadow duration-300 ${
          scrolled ? "shadow-xl" : "shadow-md"
        }`}
      >
        <div className="max-w-5xl mx-auto px-4 py-3.5 flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-3 min-w-0">
              <div ref={logoRef} className="shrink-0">
                <CareLoopMark />
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-xl font-extrabold tracking-tight leading-none">
                    Nivaaran
                  </span>
                  {authUser?.name && (
                    <span className="hidden sm:inline-block px-2 py-0.5 rounded-md bg-white/10 text-[11px] font-bold text-teal-200 truncate max-w-[140px]">
                      {authUser.name}
                    </span>
                  )}
                </div>
                <span className="text-xs text-slate-300 block truncate mt-0.5 font-mono">
                  {patientId
                    ? `#${patientId}${patientName ? ` · ${patientName}` : ""}${
                        patientPhone ? ` · ${patientPhone}` : ""
                      }`
                    : "No patient loaded"}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-1.5 shrink-0 flex-wrap justify-end">
              <div className="flex bg-slate-800/90 rounded-lg border border-slate-600 p-0.5">
                {UI_LANGUAGES.map((l) => (
                  <button
                    key={l.code}
                    type="button"
                    onClick={() => setUiLang(l.code)}
                    title={l.label}
                    className={`px-1.5 py-1 rounded text-[11px] font-extrabold ${
                      uiLang === l.code
                        ? "bg-teal-400 text-slate-950"
                        : "text-slate-200 hover:bg-white/10"
                    }`}
                  >
                    {l.short}
                  </button>
                ))}
              </div>

              <button
                type="button"
                onClick={onCycleFontScale}
                title="Adjust text size"
                className="px-2 py-1.5 rounded-lg text-xs font-extrabold border border-slate-500 bg-slate-800/90 text-white hover:bg-slate-700"
              >
                {fontScale === "xl" ? "A++" : fontScale === "large" ? "A+" : "A"}
              </button>

              <button
                type="button"
                onClick={onToggleMock}
                title="Switch between Mock Data and Live Backend"
                className={`px-2.5 py-1.5 rounded-full text-xs font-extrabold border inline-flex items-center gap-1.5 transition ${
                  useMock
                    ? "bg-amber-300 text-slate-950 border-amber-400 hover:bg-amber-200"
                    : "bg-emerald-300 text-slate-950 border-emerald-400 hover:bg-emerald-200"
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    useMock ? "bg-amber-700" : "bg-emerald-700 animate-pulse"
                  }`}
                />
                {useMock ? "MOCK" : "LIVE"}
              </button>

              {authUser && (
                <button
                  type="button"
                  onClick={onLogout}
                  className="px-2.5 py-1.5 rounded-lg text-xs font-bold border border-rose-400/60 bg-rose-900/50 hover:bg-rose-800 text-rose-100"
                >
                  {t("logout")}
                </button>
              )}
            </div>
          </div>

          <nav
            aria-label="Desktop navigation"
            className="hidden sm:flex flex-wrap gap-1.5 bg-slate-900/60 p-1.5 rounded-2xl border border-slate-700/80"
          >
            {navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                data-gsap="magnetic"
                data-magnetic-strength="0.18"
                data-cursor="OPEN"
                className={({ isActive }) =>
                  `px-3 py-2 rounded-xl text-sm font-bold transition min-h-[42px] inline-flex items-center gap-1.5 ${
                    isActive
                      ? "bg-white text-care-navy shadow-tactile"
                      : "text-slate-200 hover:bg-white/10"
                  }`
                }
              >
                <span className="font-mono text-xs opacity-65">{item.step}.</span>
                <span>{item.label}</span>
              </NavLink>
            ))}
          </nav>
        </div>
      </header>

      <nav
        aria-label="Mobile bottom navigation"
        className="sm:hidden fixed bottom-0 left-0 right-0 z-40 bg-care-navy border-t-2 border-care-teal px-1.5 py-1.5 grid grid-cols-5 gap-1 shadow-2xl"
      >
        {navItems.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            className={({ isActive }) =>
              `min-h-[52px] rounded-xl flex flex-col items-center justify-center text-[11px] font-extrabold transition px-1 text-center ${
                isActive
                  ? "bg-white text-care-navy shadow"
                  : "text-slate-200 hover:bg-slate-800"
              }`
            }
          >
            <span className="text-[10px] font-mono opacity-60 leading-none mb-0.5">
              {item.step}
            </span>
            <span className="truncate max-w-full">{item.shortLabel}</span>
          </NavLink>
        ))}
      </nav>
    </>
  );
}
