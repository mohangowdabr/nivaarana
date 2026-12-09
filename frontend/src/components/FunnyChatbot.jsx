import { useRef, useState } from "react";
import { useGSAP } from "@gsap/react";
import { ensureGsapRegistered, gsap, prefersReducedMotion } from "../animations/gsapConfig";
import { useMicroInteractions } from "../animations/useMicroInteractions";
import { sendChatMessage } from "../api";
import { useI18n } from "../i18n";

const FUN_PROMPTS = [
  "Tell me a funny pill joke!",
  "What doses are left today?",
  "Any low-stock medicines?",
  "Which medicines need a refill?",
];

export default function FunnyChatbot({ patientProfile }) {
  const { t } = useI18n();
  const rootRef = useRef(null);
  const drawerRef = useRef(null);
  const patientId = patientProfile?.patient_id || null;
  const [open, setOpen] = useState(false);

  useMicroInteractions(rootRef, [open]);

  useGSAP(
    () => {
      ensureGsapRegistered();
      if (!open || !drawerRef.current || prefersReducedMotion()) return;
      gsap.fromTo(
        drawerRef.current,
        { opacity: 0, y: 18, scale: 0.94, transformOrigin: "bottom left" },
        { opacity: 1, y: 0, scale: 1, duration: 0.36, ease: "power3.out", clearProps: "transform,opacity" }
      );
    },
    { scope: rootRef, dependencies: [open] }
  );
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: "Beep boop! I'm Dr. GigglePill—your funny Nivaaran buddy! Ask me about today's doses, low stock, or a terrible medicine pun. (Not a real doctor!)",
    },
  ]);

  async function handleSend(rawText) {
    const text = String(rawText ?? input).trim();
    if (!text || busy) return;
    setInput("");
    const nextHistory = [...messages, { role: "user", text }];
    setMessages(nextHistory);
    setBusy(true);
    try {
      const res = await sendChatMessage(text, patientId, nextHistory);
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: res?.reply || "My comedy circuits blinked! Try again." },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: "Oops! Even AI buddies need a water break. Try asking again!" },
      ]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div ref={rootRef} className="fixed bottom-20 sm:bottom-6 left-4 sm:left-6 z-40">
      {open && (
        <div
          ref={drawerRef}
          className="mb-3 w-[88vw] max-w-sm bg-white border-2 border-care-teal rounded-3xl shadow-2xl overflow-hidden flex flex-col max-h-[70vh]"
        >
          <div className="bg-care-navy text-white px-4 py-3 flex items-center justify-between">
            <div>
              <p className="font-extrabold text-sm">{t("chat_title")}</p>
              <p className="text-[11px] text-teal-200">{t("chat_subtitle")}</p>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="px-2.5 py-1 rounded-lg bg-white/15 hover:bg-white/25 text-xs font-bold"
            >
              ✕
            </button>
          </div>

          <div className="p-3.5 space-y-2.5 overflow-y-auto flex-1 bg-slate-50">
            {messages.map((m, idx) => (
              <div
                key={idx}
                className={`p-3 rounded-2xl text-sm leading-snug ${
                  m.role === "user"
                    ? "bg-care-navy text-white ml-8 rounded-br-sm"
                    : "bg-white border border-stone-300 text-slate-900 mr-6 rounded-bl-sm shadow-sm"
                }`}
              >
                {m.text}
              </div>
            ))}
            {busy && (
              <p className="text-xs text-slate-500 font-semibold italic px-1">
                Dr. GigglePill is cooking up a reply...
              </p>
            )}
          </div>

          <div className="px-3 pt-2 pb-1 flex flex-wrap gap-1.5 bg-white border-t border-stone-200">
            {FUN_PROMPTS.map((p) => (
              <button
                key={p}
                type="button"
                disabled={busy}
                onClick={() => handleSend(p)}
                className="px-2.5 py-1 rounded-full bg-care-sky hover:bg-teal-100 border border-teal-300 text-[11px] font-bold text-care-navy"
              >
                {p}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
            className="p-2.5 bg-white flex gap-2 border-t border-stone-200"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={t("chat_placeholder")}
              className="flex-1 rounded-xl border-2 border-stone-300 px-3 py-2 text-sm bg-white"
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              className="px-4 py-2 rounded-xl bg-care-teal hover:bg-care-tealDark disabled:opacity-50 text-white font-extrabold text-sm"
            >
              Send
            </button>
          </form>
        </div>
      )}

      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        data-gsap="magnetic"
        data-cursor="CHAT"
        className="h-14 px-4 rounded-full bg-care-navy hover:bg-slate-800 text-white font-extrabold text-sm border-2 border-teal-300 shadow-2xl flex items-center gap-2"
      >
        <span className="h-2.5 w-2.5 rounded-full bg-teal-300" />
        <span>{open ? "Close Buddy" : t("chat_title")}</span>
      </button>
    </div>
  );
}
