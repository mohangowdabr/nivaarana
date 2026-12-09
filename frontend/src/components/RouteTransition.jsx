import { useRef } from "react";
import { useLocation } from "react-router-dom";
import { useGSAP } from "@gsap/react";
import {
  ensureGsapRegistered,
  gsap,
  MOTION,
  prefersReducedMotion,
  ScrollTrigger,
} from "../animations/gsapConfig";

/**
 * Coordinates smooth GSAP page entrance transitions and a subtle editorial header
 * sweep when navigating between routes, preserving browser back/forward history.
 */
export default function RouteTransition({ children }) {
  const { pathname } = useLocation();
  const stageRef = useRef(null);
  const sweepRef = useRef(null);

  useGSAP(
    () => {
      ensureGsapRegistered();
      const stage = stageRef.current;
      const sweep = sweepRef.current;
      if (!stage) return;

      if (prefersReducedMotion()) {
        gsap.set(stage, { clearProps: "all", opacity: 1 });
        if (sweep) gsap.set(sweep, { scaleX: 0, opacity: 0 });
        return;
      }

      const tl = gsap.timeline();

      if (sweep) {
        tl.fromTo(
          sweep,
          { scaleX: 0, transformOrigin: "left center", opacity: 1 },
          {
            scaleX: 1,
            duration: 0.28,
            ease: "power3.inOut",
          }
        ).to(sweep, {
          scaleX: 0,
          transformOrigin: "right center",
          duration: 0.34,
          ease: MOTION.easeSmooth,
          opacity: 0.2,
        });
      }

      tl.fromTo(
        stage,
        { opacity: 0, y: 12, scale: 0.994 },
        {
          opacity: 1,
          y: 0,
          scale: 1,
          duration: 0.48,
          ease: MOTION.easeReveal,
          clearProps: "transform,opacity",
          onComplete: () => {
            ScrollTrigger.refresh();
          },
        },
        0.04
      );
    },
    { dependencies: [pathname], revertOnUpdate: true }
  );

  return (
    <div className="relative flex-1 flex flex-col">
      <div
        ref={sweepRef}
        aria-hidden="true"
        className="pointer-events-none fixed top-0 left-0 right-0 h-[3px] z-[80] bg-gradient-to-r from-care-teal via-emerald-400 to-amber-400 opacity-0 no-print"
      />
      <div ref={stageRef} className="flex-1 flex flex-col">
        {children}
      </div>
    </div>
  );
}
