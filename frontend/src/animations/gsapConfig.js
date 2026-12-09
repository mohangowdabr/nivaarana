import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { SplitText } from "gsap/SplitText";
import { Flip } from "gsap/Flip";
import { Observer } from "gsap/Observer";

let pluginsRegistered = false;

export function ensureGsapRegistered() {
  if (pluginsRegistered) return;
  gsap.registerPlugin(useGSAP, ScrollTrigger, SplitText, Flip, Observer);
  if (typeof window !== "undefined") {
    ScrollTrigger.config({
      ignoreMobileResize: true,
      limitCallbacks: true,
    });
  }
  pluginsRegistered = true;
}

ensureGsapRegistered();

export const MOTION = {
  easeHero: "power4.out",
  easeReveal: "power3.out",
  easeSmooth: "expo.out",
  easeMagneticReturn: "elastic.out(1, 0.45)",
  durationHero: 0.85,
  durationReveal: 0.65,
  durationCurtain: 0.52,
};

export const MM_QUERIES = {
  desktop: "(min-width: 1024px) and (pointer: fine)",
  tablet: "(min-width: 640px) and (max-width: 1023px)",
  mobile: "(max-width: 639px)",
  finePointer: "(pointer: fine) and (hover: hover)",
  reduced: "(prefers-reduced-motion: reduce)",
};

export function prefersReducedMotion() {
  if (typeof window === "undefined" || !window.matchMedia) return true;
  return window.matchMedia(MM_QUERIES.reduced).matches;
}

export function isFinePointer() {
  if (typeof window === "undefined" || !window.matchMedia) return false;
  return window.matchMedia(MM_QUERIES.finePointer).matches && !prefersReducedMotion();
}

export { gsap, useGSAP, ScrollTrigger, SplitText, Flip, Observer };
