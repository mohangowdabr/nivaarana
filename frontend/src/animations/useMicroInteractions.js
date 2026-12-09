import { useEffect } from "react";
import { ensureGsapRegistered, gsap, isFinePointer, MOTION } from "./gsapConfig";

/**
 * Binds lightweight GSAP magnetic pull and subtle 3D perspective card tilt
 * on desktop fine-pointer devices only. Cleans up all listeners cleanly.
 */
export function useMicroInteractions(containerRef, deps = []) {
  useEffect(() => {
    ensureGsapRegistered();
    const root = containerRef?.current;
    if (!root || !isFinePointer()) return undefined;

    const cleanups = [];

    // 1. Magnetic interactive elements ([data-gsap="magnetic"])
    const magneticNodes = Array.from(root.querySelectorAll("[data-gsap~='magnetic']"));
    magneticNodes.forEach((node) => {
      const strength = Number(node.dataset.magneticStrength) || 0.24;
      const xTo = gsap.quickTo(node, "x", { duration: 0.35, ease: "power3.out" });
      const yTo = gsap.quickTo(node, "y", { duration: 0.35, ease: "power3.out" });

      const onMove = (e) => {
        const rect = node.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const dx = (e.clientX - (rect.left + rect.width / 2)) * strength;
        const dy = (e.clientY - (rect.top + rect.height / 2)) * strength;
        xTo(Math.max(-10, Math.min(10, dx)));
        yTo(Math.max(-8, Math.min(8, dy)));
      };

      const onLeave = () => {
        gsap.to(node, {
          x: 0,
          y: 0,
          duration: 0.55,
          ease: MOTION.easeMagneticReturn,
          clearProps: "x,y",
        });
      };

      node.addEventListener("pointermove", onMove, { passive: true });
      node.addEventListener("pointerleave", onLeave);
      cleanups.push(() => {
        node.removeEventListener("pointermove", onMove);
        node.removeEventListener("pointerleave", onLeave);
        gsap.set(node, { clearProps: "x,y" });
      });
    });

    // 2. Subtle 3D Perspective Tilt Cards ([data-gsap="tilt-card"])
    const tiltCards = Array.from(root.querySelectorAll("[data-gsap~='tilt-card']"));
    tiltCards.forEach((card) => {
      const maxTilt = Number(card.dataset.tiltMax) || 3.8;
      gsap.set(card, { transformPerspective: 960, transformStyle: "preserve-3d" });
      const rxTo = gsap.quickTo(card, "rotationX", { duration: 0.38, ease: "power2.out" });
      const ryTo = gsap.quickTo(card, "rotationY", { duration: 0.38, ease: "power2.out" });
      const yTo = gsap.quickTo(card, "y", { duration: 0.38, ease: "power2.out" });

      const onMove = (e) => {
        const rect = card.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const px = (e.clientX - rect.left) / rect.width - 0.5;
        const py = (e.clientY - rect.top) / rect.height - 0.5;
        rxTo(-py * maxTilt * 2);
        ryTo(px * maxTilt * 2);
        yTo(-2);
      };

      const onLeave = () => {
        gsap.to(card, {
          rotationX: 0,
          rotationY: 0,
          y: 0,
          duration: 0.5,
          ease: "power3.out",
          clearProps: "rotationX,rotationY,y",
        });
      };

      card.addEventListener("pointermove", onMove, { passive: true });
      card.addEventListener("pointerleave", onLeave);
      cleanups.push(() => {
        card.removeEventListener("pointermove", onMove);
        card.removeEventListener("pointerleave", onLeave);
        gsap.set(card, { clearProps: "rotationX,rotationY,y,transformPerspective,transformStyle" });
      });
    });

    return () => {
      cleanups.forEach((fn) => fn());
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}
