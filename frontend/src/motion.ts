import type { RouteLocationNormalized, Router } from "vue-router";

import { pageDirection } from "@/router/routes";

/** The springs and times are custom properties of `app.scss`. */
const property = (name: string) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim();
/** 0 without the style sheet. */
export const time = (name: string) => Number.parseFloat(property(name)) || 0;
export const isReduced = () =>
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;
export const longMove = () => ({
  duration: time("--move-time"),
  easing: property("--spring-soft") || "ease"
});

/** Grows an element from a box on the screen, or closes it into the box. */
export async function morph(
  element: HTMLElement,
  box: DOMRect,
  { closes = false } = {}
) {
  for (const animation of element.getAnimations()) animation.cancel();
  if (isReduced()) return;
  const own = element.getBoundingClientRect();
  const scale = [box.width / own.width, box.height / own.height] as const;
  // The own transform of the element moves its center away from the origin of the scale.
  const { e, f } = new DOMMatrix(getComputedStyle(element).transform);
  const x = box.x + box.width / 2 - own.x - own.width / 2 + e * (1 - scale[0]);
  const y =
    box.y + box.height / 2 - own.y - own.height / 2 + f * (1 - scale[1]);
  const small = { translate: `${x}px ${y}px`, scale: scale.join(" ") };
  const large = { translate: "0px 0px", scale: "1 1" };
  await element
    .animate(closes ? [large, small] : [small, large], {
      ...longMove(),
      ...(closes && {
        duration: time("--leave-time"),
        easing: "ease-in",
        fill: "forwards"
      })
    })
    .finished.catch(() => undefined);
}

const SLIDE = 48;
let arrival: Promise<unknown> = Promise.resolve();
/** Settles when the present page is at its place. */
export const pageArrival = () => arrival;

/**
 * Changes the page with a slide. Only the old page is a picture, because the user cannot
 * click an element that is in a view transition. The new page is live, and an animation
 * moves its content.
 */
export function slidePage(direction: 1 | -1, update: () => unknown) {
  const root = document.documentElement;
  let arrive: (moves?: Promise<unknown>) => void;
  arrival = new Promise(resolve => (arrive = resolve));

  async function change() {
    root.classList.remove("slides");
    let moves;
    try {
      await update();
      if (!isReduced()) moves = slideParts();
    } finally {
      arrive(moves);
    }
  }

  function slideParts() {
    // A transform of the page would move its fixed header and footer.
    const parts = document.querySelectorAll(
      ".q-page > :not(.q-header, .q-footer)"
    );
    return Promise.allSettled(
      Array.from(
        parts,
        part =>
          part.animate(
            [
              { transform: `translateX(${direction * SLIDE}px)`, opacity: 0 },
              { transform: "none", opacity: 1 }
            ],
            longMove()
          ).finished
      )
    );
  }

  if (!document.startViewTransition) return change();
  root.classList.add("slides");
  root.classList.toggle("slides-back", direction < 0);
  const transition = document.startViewTransition(change);
  // The browser skips the animation if a new one starts, or if the page is hidden.
  transition.ready.catch(() => undefined);
  return transition.updateCallbackDone;
}

/** Slides between the pages of the router. The code of a page loads before its slide. */
export function slidePages(router: Router) {
  const shown = new WeakMap<RouteLocationNormalized, () => void>();
  let isAnimated = false;
  // Some browsers animate a swipe back themselves.
  window.addEventListener("popstate", event => {
    isAnimated = event.hasUAVisualTransition;
  });

  router.beforeResolve((to, from) => {
    const direction = isAnimated ? 0 : pageDirection(to, from);
    isAnimated = false;
    if (!direction) return undefined;
    return new Promise<void>(resolve => {
      const update = () =>
        new Promise<void>(done => {
          shown.set(to, done);
          resolve();
        });
      void slidePage(direction, update);
    });
  });
  // In the next task, the page is in the document and the router has scrolled.
  router.afterEach(to => {
    setTimeout(() => shown.get(to)?.());
  });
}
