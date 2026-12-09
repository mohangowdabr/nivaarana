import { useGSAP } from "@gsap/react";
import {
  ensureGsapRegistered,
  gsap,
  MOTION,
  MM_QUERIES,
  ScrollTrigger,
  SplitText,
} from "./gsapConfig";

/**
 * Reusable page-level GSAP motion hook.
 * Animates hero typography (SplitText line/word mask), layered hero elements,
 * scroll-triggered section & card staggers, image clip-path reveals, meters, and count-ups.
 *
 * Automatically cleans up via gsap.context + gsap.matchMedia and respects prefers-reduced-motion.
 */
export function usePageMotion(containerRef, deps = []) {
  useGSAP(
    () => {
      ensureGsapRegistered();
      const root = containerRef?.current;
      if (!root) return undefined;

      const splitInstances = [];
      const mm = gsap.matchMedia();

      const clearAllReveals = () => {
        const targets = root.querySelectorAll(
          "[data-gsap~='hero-title'], [data-gsap~='hero-sub'], [data-gsap~='hero-actions'] > *, [data-gsap~='reveal'], [data-gsap~='stagger-item'], [data-gsap~='image-reveal'], [data-gsap~='text-reveal'], [data-gsap~='meter']"
        );
        if (targets.length > 0) {
          gsap.set(targets, { clearProps: "all", opacity: 1, clipPath: "none" });
        }
      };

      mm.add(MM_QUERIES.reduced, () => {
        clearAllReveals();
      });

      mm.add(`not ${MM_QUERIES.reduced}`, () => {
        const isDesktop = window.matchMedia(MM_QUERIES.desktop).matches;
        const isMobile = window.matchMedia(MM_QUERIES.mobile).matches;

        // 1. Hero Timeline (title mask -> subtitle -> layered actions)
        const heroTl = gsap.timeline({
          defaults: { ease: MOTION.easeHero },
        });

        const heroTitles = gsap.utils.toArray("[data-gsap~='hero-title']", root);
        heroTitles.forEach((el) => {
          try {
            const split = SplitText.create(el, {
              type: "lines,words",
              mask: "lines",
              aria: "auto",
            });
            splitInstances.push(split);
            if (split.words?.length) {
              heroTl.from(
                split.words,
                {
                  yPercent: 112,
                  opacity: 0,
                  duration: isMobile ? 0.55 : MOTION.durationHero,
                  stagger: isMobile ? 0.025 : 0.04,
                  clearProps: "transform",
                },
                0.04
              );
            }
          } catch {
            heroTl.fromTo(
              el,
              { y: 18, opacity: 0 },
              { y: 0, opacity: 1, duration: 0.65, clearProps: "transform,opacity" },
              0.04
            );
          }
        });

        const heroSubs = gsap.utils.toArray("[data-gsap~='hero-sub']", root);
        if (heroSubs.length) {
          heroTl.fromTo(
            heroSubs,
            { y: 14, opacity: 0 },
            {
              y: 0,
              opacity: 1,
              duration: 0.6,
              stagger: 0.06,
              ease: MOTION.easeReveal,
              clearProps: "transform,opacity",
            },
            heroTitles.length ? 0.22 : 0.05
          );
        }

        const heroActions = gsap.utils.toArray("[data-gsap~='hero-actions'] > *", root);
        if (heroActions.length) {
          heroTl.fromTo(
            heroActions,
            { y: 14, opacity: 0, scale: 0.96 },
            {
              y: 0,
              opacity: 1,
              scale: 1,
              duration: 0.5,
              stagger: 0.05,
              ease: MOTION.easeReveal,
              clearProps: "transform,opacity",
            },
            0.28
          );
        }

        // 2. Scroll-triggered editorial typography reveals
        const textReveals = gsap.utils.toArray("[data-gsap~='text-reveal']", root);
        textReveals.forEach((el) => {
          try {
            const split = SplitText.create(el, {
              type: "lines,words",
              mask: "lines",
              aria: "auto",
            });
            splitInstances.push(split);
            if (split.words?.length) {
              gsap.from(split.words, {
                yPercent: 105,
                opacity: 0,
                duration: 0.7,
                stagger: 0.03,
                ease: MOTION.easeHero,
                clearProps: "transform",
                scrollTrigger: {
                  trigger: el,
                  start: "top 90%",
                  once: true,
                },
              });
            }
          } catch {
            gsap.fromTo(
              el,
              { y: 16, opacity: 0 },
              {
                y: 0,
                opacity: 1,
                duration: 0.55,
                clearProps: "transform,opacity",
                scrollTrigger: { trigger: el, start: "top 90%", once: true },
              }
            );
          }
        });

        // 3. Cinematic Image Reveals (clip-path inset + gentle scale + subtle desktop parallax)
        const imageReveals = gsap.utils.toArray("[data-gsap~='image-reveal']", root);
        imageReveals.forEach((wrap) => {
          const img = wrap.querySelector("img") || wrap;
          gsap.fromTo(
            wrap,
            {
              clipPath: "inset(8% 0% 10% 0% round 14px)",
              opacity: 0,
            },
            {
              clipPath: "inset(0% 0% 0% 0% round 14px)",
              opacity: 1,
              duration: isMobile ? 0.65 : 0.95,
              ease: MOTION.easeSmooth,
              clearProps: "clipPath,opacity",
              scrollTrigger: {
                trigger: wrap,
                start: "top 88%",
                once: true,
              },
            }
          );

          if (img !== wrap) {
            gsap.fromTo(
              img,
              { scale: 1.07 },
              {
                scale: 1,
                duration: 1.05,
                ease: MOTION.easeSmooth,
                clearProps: "transform",
                scrollTrigger: {
                  trigger: wrap,
                  start: "top 88%",
                  once: true,
                },
              }
            );
          }

          if (isDesktop) {
            gsap.fromTo(
              img,
              { yPercent: -3 },
              {
                yPercent: 3,
                ease: "none",
                scrollTrigger: {
                  trigger: wrap,
                  start: "top bottom",
                  end: "bottom top",
                  scrub: 0.6,
                },
              }
            );
          }
        });

        // 4. Section Entrances
        const reveals = gsap.utils.toArray("[data-gsap~='reveal']", root);
        reveals.forEach((section) => {
          gsap.fromTo(
            section,
            { y: isMobile ? 16 : 24, opacity: 0 },
            {
              y: 0,
              opacity: 1,
              duration: isMobile ? 0.45 : MOTION.durationReveal,
              ease: MOTION.easeReveal,
              clearProps: "transform,opacity",
              scrollTrigger: {
                trigger: section,
                start: "top 91%",
                once: true,
              },
            }
          );
        });

        // 5. Staggered Card Groups (batch / group scroll reveal)
        const groups = gsap.utils.toArray("[data-gsap~='stagger-group']", root);
        groups.forEach((group) => {
          const items = gsap.utils.toArray("[data-gsap~='stagger-item']", group);
          if (!items.length) return;
          gsap.fromTo(
            items,
            { y: isMobile ? 14 : 22, opacity: 0, scale: 0.985 },
            {
              y: 0,
              opacity: 1,
              scale: 1,
              duration: isMobile ? 0.45 : 0.6,
              stagger: isMobile ? 0.04 : 0.065,
              ease: MOTION.easeReveal,
              clearProps: "transform,opacity",
              scrollTrigger: {
                trigger: group,
                start: "top 90%",
                once: true,
              },
            }
          );
        });

        // 6. Progress Meters & Adherence Bars (scaleX)
        const meters = gsap.utils.toArray("[data-gsap~='meter']", root);
        if (meters.length) {
          gsap.fromTo(
            meters,
            { scaleX: 0, transformOrigin: "left center" },
            {
              scaleX: 1,
              duration: 0.85,
              stagger: 0.04,
              ease: MOTION.easeSmooth,
              clearProps: "transform,transformOrigin",
              scrollTrigger: {
                trigger: meters[0],
                start: "top 94%",
                once: true,
              },
            }
          );
        }

        // 7. Count-Up Numbers ([data-gsap="countup"])
        const counters = gsap.utils.toArray("[data-gsap~='countup']", root);
        counters.forEach((el) => {
          const target = Number(el.dataset.countTo);
          const suffix = el.dataset.countSuffix || "";
          if (!Number.isFinite(target)) return;
          const obj = { val: 0 };
          gsap.to(obj, {
            val: target,
            duration: 0.9,
            ease: MOTION.easeReveal,
            scrollTrigger: {
              trigger: el,
              start: "top 92%",
              once: true,
            },
            onUpdate: () => {
              el.textContent = `${Math.round(obj.val)}${suffix}`;
            },
            onComplete: () => {
              el.textContent = `${target}${suffix}`;
            },
          });
        });

        ScrollTrigger.refresh();
      });

      return () => {
        splitInstances.forEach((s) => {
          try {
            s.revert();
          } catch {
            // ignore
          }
        });
        mm.revert();
      };
    },
    { scope: containerRef, dependencies: deps, revertOnUpdate: true }
  );
}
