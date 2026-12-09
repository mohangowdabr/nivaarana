import { useCallback, useEffect, useRef, useState } from "react";
import { PATIENT_LANGUAGES } from "../i18n";

const KEYPAD_BUTTONS = [
  {
    key: "1",
    sub: "TAKEN",
    tone: "bg-emerald-700 hover:bg-emerald-600 text-white border-emerald-400 shadow-[0_3px_0_0_#064e3b]",
  },
  {
    key: "2",
    sub: "LATER",
    tone: "bg-amber-600 hover:bg-amber-500 text-white border-amber-300 shadow-[0_3px_0_0_#78350f]",
  },
  {
    key: "3",
    sub: "SKIP",
    tone: "bg-slate-700 hover:bg-slate-600 text-white border-slate-500 shadow-[0_3px_0_0_#1e293b]",
  },
  { key: "4", sub: "" },
  { key: "5", sub: "" },
  { key: "6", sub: "" },
  { key: "7", sub: "" },
  { key: "8", sub: "" },
  {
    key: "9",
    sub: "UNWELL",
    tone: "bg-rose-700 hover:bg-rose-600 text-white border-rose-400 shadow-[0_3px_0_0_#881337]",
  },
  { key: "*", sub: "PREV" },
  {
    key: "0",
    sub: "SPEAK",
    tone: "bg-care-teal hover:bg-teal-600 text-white border-teal-300 shadow-[0_3px_0_0_#074f4f]",
  },
  { key: "#", sub: "NEXT" },
];

const SAMPLE_REPLIES = [
  { label: "EN: Took it", text: "Yes I took it" },
  { label: "HI: हाँ खा लिया", text: "हाँ खा लिया" },
  { label: "HI: तबीयत खराब", text: "tabiyat kharab hai" },
  { label: "KN: ತೆಗೆದುಕೊಂಡೆ", text: "ತೆಗೆದುಕೊಂಡೆ" },
  { label: "KN: ಆಮೇಲೆ", text: "oota aadmele" },
];

export function pickSpeechVoice(targetLang) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    return null;
  }
  const voices = window.speechSynthesis.getVoices() || [];
  if (voices.length === 0) return null;
  const prefix = String(targetLang || "en").split("-")[0].toLowerCase();
  return (
    voices.find((v) => v.lang.toLowerCase() === targetLang.toLowerCase()) ||
    voices.find((v) => v.lang.toLowerCase().startsWith(prefix)) ||
    voices.find((v) => v.lang.toLowerCase().startsWith("en")) ||
    voices[0]
  );
}

export function getSpeechRecognitionCtor() {
  if (typeof window === "undefined") return null;
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

export default function KeypadSimulator({
  doses,
  patientName,
  language = "hi",
  busy,
  onRespond,
  onSos,
}) {
  const actionable = doses.filter(
    (d) => d.status === "pending" || d.status === "sent"
  );
  const [index, setIndex] = useState(0);
  const [lastFeedback, setLastFeedback] = useState("");
  const [replyText, setReplyText] = useState("");
  const [listening, setListening] = useState(false);
  const recognitionRef = useRef(null);

  const safeIndex = actionable.length > 0 ? index % actionable.length : 0;
  const activeDose = actionable[safeIndex] || null;

  const speakPrompt = useCallback(() => {
    const isHindi = language === "hi";
    const isKannada = language === "kn";
    if (!activeDose) {
      const idleMsg = "All scheduled reminders are answered.";
      setLastFeedback(idleMsg);
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(idleMsg);
        const voice = pickSpeechVoice("en-IN");
        if (voice) utter.voice = voice;
        window.speechSynthesis.speak(utter);
      }
      return;
    }

    const targetLang =
      PATIENT_LANGUAGES.find((l) => l.code === language)?.locale || "en-IN";
    const text = isHindi
      ? `Namaste ${patientName || "ji"}. ${activeDose.medicine_name}, ${activeDose.dose_per_intake} lene ka samay ho gaya hai. Dawa le li ho to 1 dabayein, baad ke liye 2 dabayein, ya tabiyat theek na ho to 9 dabayein.`
      : isKannada
      ? `Namaskara ${patientName || ""}. ${activeDose.medicine_name}, ${activeDose.dose_per_intake} tegedukolluva samaya aagide. Tegedukondiddare 1 otti, aamele 2 otti, husharilladiddare 9 otti.`
      : `Hello ${patientName || ""}. Time for ${activeDose.medicine_name}, ${activeDose.dose_per_intake}. Press 1 for taken, 2 for later, 3 to skip, or 9 if unwell.`;

    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      const voice = pickSpeechVoice(targetLang);
      if (voice) {
        utter.voice = voice;
        utter.lang = voice.lang;
      } else {
        utter.lang = "en-US";
      }
      utter.rate = 0.92;
      window.speechSynthesis.speak(utter);
      setLastFeedback(`Speaking: "${text}"`);
    } else {
      setLastFeedback(text);
    }
  }, [activeDose, language, patientName]);

  const processVoiceTranscript = useCallback(
    async (transcript) => {
      const clean = String(transcript || "").trim();
      const low = clean.toLowerCase();
      if (!clean) return;

      if (/\b(sos|emergency|help me|bachao|madad)\b/i.test(low)) {
        setLastFeedback(`Voice "${clean}" → Triggered SOS!`);
        await onSos?.(`Voice command: ${clean}`);
        return;
      }
      if (/\b(speak|read|repeat|sunao)\b/i.test(low)) {
        speakPrompt();
        return;
      }
      if (!activeDose) {
        setLastFeedback(`Voice heard "${clean}", but no due doses remain.`);
        return;
      }

      if (/\b(one|1|taken|took|le liya|kha liya|tagonde|done|yes)\b/i.test(low)) {
        await onRespond(activeDose.id, "taken", `Voice command: ${clean}`);
        setLastFeedback(`Voice "${clean}" → Marked ${activeDose.medicine_name} Taken`);
        return;
      }
      if (/\b(two|2|later|baad|aamele|snooze)\b/i.test(low)) {
        await onRespond(activeDose.id, "later", `Voice command: ${clean}`);
        setLastFeedback(`Voice "${clean}" → Snoozed ${activeDose.medicine_name} for Later`);
        return;
      }
      if (/\b(three|3|skip|skipped|nahi|beda)\b/i.test(low)) {
        await onRespond(activeDose.id, "skipped", `Voice command: ${clean}`);
        setLastFeedback(`Voice "${clean}" → Skipped ${activeDose.medicine_name}`);
        return;
      }
      if (/\b(nine|9|unwell|sick|dizzy|kharab|husharilla)\b/i.test(low)) {
        await onRespond(activeDose.id, "unwell", `Voice command: ${clean}`);
        setLastFeedback(`Voice "${clean}" → Sent Unwell alert`);
        return;
      }

      const res = await onRespond(activeDose.id, "auto", clean);
      const label = res?.interpreted ? ` → AI: ${res.interpreted}` : "";
      setLastFeedback(`Voice "${clean}"${label}`);
    },
    [activeDose, onRespond, onSos, speakPrompt]
  );

  const toggleVoiceListening = useCallback(() => {
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setLastFeedback(
        "Browser microphone SpeechRecognition is unavailable here (use Chrome/Edge on localhost or type below)."
      );
      return;
    }

    const recognition = new Ctor();
    recognition.lang =
      PATIENT_LANGUAGES.find((l) => l.code === language)?.locale || "en-IN";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => {
      setListening(true);
      setLastFeedback('Listening... say "taken", "later", "skip", "unwell", or "SOS".');
    };
    recognition.onresult = async (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript || "";
      setListening(false);
      await processVoiceTranscript(transcript);
    };
    recognition.onerror = (event) => {
      setListening(false);
      const errCode = event?.error || "error";
      setLastFeedback(
        errCode === "not-allowed"
          ? "Microphone permission denied. Allow mic access in browser address bar or type reply below."
          : `Voice recognition stopped (${errCode}). You can also type your reply below.`
      );
    };
    recognition.onend = () => {
      setListening(false);
    };

    recognitionRef.current = recognition;
    recognition.start();
  }, [language, listening, processVoiceTranscript]);

  useEffect(() => {
    return () => {
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore cleanup error
      }
    };
  }, []);

  const handleKeyPress = useCallback(
    async (key) => {
      if (busy) return;
      if (key === "*") {
        setIndex((i) => Math.max(0, i - 1));
        return;
      }
      if (key === "#") {
        setIndex((i) => i + 1);
        return;
      }
      if (key === "0") {
        speakPrompt();
        return;
      }
      if (!activeDose) return;

      if (key === "1") {
        setLastFeedback(`Pressed 1 → Marked ${activeDose.medicine_name} Taken`);
        await onRespond(activeDose.id, "taken", "Pressed 1 on patient keypad");
      } else if (key === "2") {
        setLastFeedback(`Pressed 2 → Snoozed ${activeDose.medicine_name} for Later`);
        await onRespond(activeDose.id, "later", "Pressed 2 on patient keypad");
      } else if (key === "3") {
        setLastFeedback(`Pressed 3 → Skipped ${activeDose.medicine_name}`);
        await onRespond(activeDose.id, "skipped", "Pressed 3 on patient keypad");
      } else if (key === "9") {
        setLastFeedback(
          `Pressed 9 → Sent Unwell alert to caregiver for ${activeDose.medicine_name}`
        );
        await onRespond(
          activeDose.id,
          "unwell",
          "Pressed 9 on patient keypad (Unwell)"
        );
      }
    },
    [activeDose, busy, onRespond, speakPrompt]
  );

  useEffect(() => {
    function onKeyDown(e) {
      if (
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLTextAreaElement ||
        e.target instanceof HTMLSelectElement
      ) {
        return;
      }
      if (["1", "2", "3", "9", "0", "*", "#"].includes(e.key)) {
        handleKeyPress(e.key);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleKeyPress]);

  return (
    <div className="bg-gradient-to-b from-slate-800 to-slate-950 text-white rounded-[2.25rem] p-5 border-4 border-slate-600 shadow-2xl max-w-sm mx-auto space-y-4">
      <div className="flex flex-col items-center gap-1.5">
        <div className="h-1.5 w-16 rounded-full bg-slate-600" />
        <span className="text-[10px] font-mono uppercase tracking-[0.2em] text-slate-400">
          Nivaaran · Keypad &amp; Voice Handset
        </span>
      </div>

      <div className="bg-[#082A24] border-4 border-slate-700 rounded-2xl p-4 space-y-2.5 min-h-[168px] flex flex-col justify-between shadow-inner">
        <div className="flex items-center justify-between text-[11px] font-mono text-emerald-300/90 border-b border-emerald-800/70 pb-1.5">
          <span>NIVAARAN GSM</span>
          <span>{String(language || "en").toUpperCase()} · 100%</span>
        </div>

        {activeDose ? (
          <>
            <div className="space-y-1">
              <p className="text-[11px] font-mono font-bold text-amber-300 uppercase">
                Reminder ({safeIndex + 1}/{actionable.length})
              </p>
              <p className="text-xl font-extrabold text-white leading-tight">
                {activeDose.medicine_name}
              </p>
              <p className="text-sm text-emerald-100 font-semibold">
                Dose: {activeDose.dose_per_intake}
              </p>
            </div>
            <p className="text-[11px] text-emerald-200 border-t border-emerald-800/80 pt-2 leading-snug">
              {language === "hi"
                ? "1: ले ली · 2: बाद में · 3: छोड़ें · 9: तबीयत ठीक नहीं · 0: बोलें"
                : language === "kn"
                ? "1: ತೆಗೆದುಕೊಂಡೆ · 2: ಆಮೇಲೆ · 3: ಬೇಡ · 9: ಹುಷಾರಿಲ್ಲ · 0: ಕೇಳಿ"
                : "1: Taken · 2: Later · 3: Skip · 9: Unwell · 0: Speak"}
            </p>
          </>
        ) : (
          <div className="text-center my-auto space-y-1 py-4">
            <p className="text-base font-extrabold text-emerald-200">
              All reminders answered!
            </p>
            <p className="text-xs text-emerald-300/80">
              Handset idle — waiting for next scheduled dose.
            </p>
          </div>
        )}
      </div>

      {lastFeedback && (
        <p className="text-xs text-amber-300 font-bold text-center bg-slate-900/80 rounded-lg py-1.5 px-2 border border-amber-400/30">
          {lastFeedback}
        </p>
      )}

      {/* Voice Command Mic Button */}
      <button
        type="button"
        disabled={busy}
        onClick={toggleVoiceListening}
        className={`w-full py-2.5 px-3 rounded-2xl border-2 font-extrabold text-sm flex items-center justify-center gap-2 transition ${
          listening
            ? "bg-amber-400 text-slate-950 border-amber-200 animate-pulse"
            : "bg-slate-800 hover:bg-slate-700 text-teal-200 border-teal-500"
        }`}
      >
        <span>{listening ? "Listening... Tap to Stop" : "Speak Voice Command (Mic)"}</span>
      </button>

      {/* Sculpted 12-Key Physical Keypad */}
      <div className="grid grid-cols-3 gap-2.5">
        {KEYPAD_BUTTONS.map((btn) => {
          const isActionKey = ["1", "2", "3", "9", "0", "*", "#"].includes(
            btn.key
          );
          return (
            <button
              key={btn.key}
              type="button"
              disabled={busy || !isActionKey}
              onClick={() => handleKeyPress(btn.key)}
              className={`min-h-[58px] rounded-2xl border-2 flex flex-col items-center justify-center font-extrabold transition active:translate-y-0.5 ${
                btn.tone ||
                (isActionKey
                  ? "bg-slate-800 hover:bg-slate-700 text-white border-slate-500 shadow-[0_3px_0_0_#0f172a]"
                  : "bg-slate-900/60 text-slate-600 border-slate-800 cursor-default")
              }`}
            >
              <span className="text-xl font-mono leading-none">{btn.key}</span>
              {btn.sub && (
                <span className="text-[10px] tracking-wider mt-1 font-extrabold">
                  {btn.sub}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <p className="text-[11px] text-slate-400 text-center">
        Tap keys or press <span className="font-mono text-slate-200">1 2 3 9 0</span> on keyboard
      </p>

      {onSos && (
        <button
          type="button"
          disabled={busy}
          onClick={async () => {
            setLastFeedback("SOS sent to caregiver!");
            await onSos("Keypad handset SOS button");
          }}
          className="w-full py-2.5 rounded-2xl bg-rose-700 hover:bg-rose-600 border-2 border-rose-400 text-white font-extrabold text-sm tracking-wide shadow"
        >
          EMERGENCY SOS ALERT
        </button>
      )}

      {activeDose && (
        <div className="pt-3 border-t border-slate-700 space-y-2">
          <p className="text-[11px] font-bold uppercase tracking-wider text-teal-300">
            AI Reply Interpreter (EN / HI / KN)
          </p>
          <div className="flex flex-wrap gap-1.5">
            {SAMPLE_REPLIES.map((s) => (
              <button
                key={s.text}
                type="button"
                onClick={() => setReplyText(s.text)}
                className="px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-600 text-[11px] text-slate-200"
              >
                {s.label}
              </button>
            ))}
          </div>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!replyText.trim() || busy) return;
              const txt = replyText.trim();
              const res = await onRespond(activeDose.id, "auto", txt);
              const label = res?.interpreted ? ` → AI: ${res.interpreted}` : "";
              setLastFeedback(`Sent "${txt}"${label}`);
              setReplyText("");
            }}
            className="flex gap-1.5"
          >
            <input
              type="text"
              value={replyText}
              onChange={(e) => setReplyText(e.target.value)}
              placeholder='Type reply (e.g. "le liya")'
              className="flex-1 rounded-xl bg-slate-900 border border-slate-600 px-3 py-2 text-xs text-white placeholder-slate-400"
            />
            <button
              type="submit"
              disabled={busy || !replyText.trim()}
              className="px-3 py-2 rounded-xl bg-care-teal hover:bg-teal-600 disabled:opacity-50 text-xs font-extrabold text-white"
            >
              Send
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
