import { useEffect, useRef, useState } from "react";
import { ensureGsapRegistered, gsap, isFinePointer } from "../animations/gsapConfig";

/**
 * Editorial GSAP interactive cursor for fine-pointer desktop devices only.
 * Displays a smooth dot + trailing ring + context-aware pill label (e.g., VIEW, ORDER, CALL)
 * without obstructing native clicks, forms, keyboard navigation, or touch input.
 */
export default function CustomCursor() {
  const [enabled, setEnabled] = useState(false);
  const [label, setLabel] = useState("");
  const dotRef = useRef(null);
  const ringRef = useRef(null);
  const labelRef = useRef(null);

  useEffect(() => {
    setEnabled(isFinePointer());
    const mqPointer = window.matchMedia("(pointer: fine) and (hover: hover)");
    const mqReduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setEnabled(isFinePointer());
    mqPointer.addEventListener?.("change", sync);
    mqReduced.addEventListener?.("change", sync);
    return () => {
      mqPointer.removeEventListener?.("change", sync);
      mqReduced.removeEventListener?.("change", sync);
    };
  }, []);

  useEffect(() => {
    if (!enabled) return undefined;
    ensureGsapRegistered();

    const dot = dotRef.current;
    const ring = ringRef.current;
    const labelEl = labelRef.current;
    if (!dot || !ring) return undefined;

    gsap.set([dot, ring], { xPercent: -50, yPercent: -50, opacity: 0 });
    const dotX = gsap.quickTo(dot, "x", { duration: 0.12, ease: "power3.out" });
    const dotY = gsap.quickTo(dot, "y", { duration: 0.12, ease: "power3.out" });
    const ringX = gsap.quickTo(ring, "x", { duration: 0.34, ease: "power3.out" });
    const ringY = gsap.quickTo(ring, "y", { duration: 0.34, ease: "power3.out" });

    let visible = false;
    let activeInteractive = false;

    const showCursor = () => {
      if (visible) return;
      visible = true;
      gsap.to([dot, ring], { opacity: 1, duration: 0.2, overwrite: "auto" });
    };

    const hideCursor = () => {
      visible = false;
      gsap.to([dot, ring], { opacity: 0, duration: 0.18, overwrite: "auto" });
    };

    const setCursorState = (nextLabel, interactive, overFormField) => {
      setLabel(nextLabel);
      if (overFormField) {
        gsap.to(dot, { scale: 0.6, opacity: 0.35, duration: 0.18 });
        gsap.to(ring, { scale: 0.65, opacity: 0.25, duration: 0.2 });
        return;
      }

      if (nextLabel) {
        gsap.to(dot, { scale: 0, opacity: 0, duration: 0.16 });
        gsap.to(ring, {
          width: Math.max(66, nextLabel.length * 10 + 28),
          height: 32,
          borderRadius: 999,
          backgroundColor: "rgba(11, 34, 57, 0.92)",
          borderColor: "rgba(20, 184, 166, 0.85)",
          opacity: 1,
          scale: 1,
          duration: 0.25,
          ease: "power3.out",
        });
        if (labelEl) gsap.to(labelEl, { opacity: 1, scale: 1, duration: 0.2 });
      } else if (interactive !== activeInteractive || visible) {
        activeInteractive = interactive;
        gsap.to(dot, {
          scale: interactive ? 1.35 : 1,
          opacity: 1,
          duration: 0.18,
        });
        gsap.to(ring, {
          width: interactive ? 44 : 32,
          height: interactive ? 44 : 32,
          borderRadius: 999,
          backgroundColor: interactive
            ? "rgba(11, 110, 110, 0.1)"
            : "rgba(11, 110, 110, 0)",
          borderColor: interactive
            ? "rgba(11, 110, 110, 0.75)"
            : "rgba(11, 34, 57, 0.32)",
          opacity: 1,
          scale: 1,
          duration: 0.25,
          ease: "power3.out",
        });
        if (labelEl) gsap.to(labelEl, { opacity: 0, scale: 0.85, duration: 0.14 });
      }
    };

    const onMove = (e) => {
      showCursor();
      dotX(e.clientX);
      dotY(e.clientY);
      ringX(e.clientX);
      ringY(e.clientY);

      const target = e.target;
      if (!(target instanceof Element)) return;

      const overField = Boolean(target.closest("input, textarea, select, [contenteditable='true']"));
      const cursorTag = target.closest("[data-cursor]");
      const interactiveEl = target.closest("a, button, [role='button'], summary, label");
      const nextLabel = !overField && cursorTag ? (cursorTag.dataset.cursor || "").trim() : "";
      setCursorState(nextLabel, Boolean(interactiveEl), overField);
    };

    const onDown = () => {
      gsap.to(ring, { scale: 0.88, duration: 0.12, ease: "power2.out" });
    };

    const onUp = () => {
      gsap.to(ring, { scale: 1, duration: 0.22, ease: "power2.out" });
    };

    const onTouchStart = () => hideCursor();

    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerdown", onDown, { passive: true });
    window.addEventListener("pointerup", onUp, { passive: true });
    window.addEventListener("touchstart", onTouchStart, { passive: true });
    document.addEventListener("mouseleave", hideCursor);

    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerdown", onDown);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("touchstart", onTouchStart);
      document.removeEventListener("mouseleave", hideCursor);
    };
  }, [enabled]);

  if (!enabled) return null;

  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-[90] overflow-hidden no-print"
    >
      <div
        ref={ringRef}
        className="fixed top-0 left-0 flex items-center justify-center border-2 border-care-navy/30 transition-colors"
        style={{ width: 32, height: 32, borderRadius: 999 }}
      >
        <span
          ref={labelRef}
          className="text-[10px] font-mono font-extrabold tracking-[0.14em] uppercase text-white opacity-0 select-none whitespace-nowrap"
        >
          {label}
        </span>
      </div>
      <div
        ref={dotRef}
        className="fixed top-0 left-0 h-2 w-2 rounded-full bg-care-teal shadow-sm"
      />
    </div>
  );
}
