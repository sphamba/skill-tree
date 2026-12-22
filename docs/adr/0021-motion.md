# 0021: Motion

## Context

The app must feel lively: each interaction and each change of a page has a short movement with a small bounce. The movement must not slow down the learner, and it must also be smooth on a phone.

## Decision

- The springs and the times are custom properties in the "Motion" part of `app.scss`. All components and `src/motion.ts` use them. The app has no animation library.
- The springs are `linear()` easing functions. `--spring` goes 10% too far and is for small movements. `--spring-soft` goes 2% too far and is for movements across the screen, where 10% would be too much. A browser without `linear()` gets a `cubic-bezier()`.

| Property | Time | Use |
| --- | --- | --- |
| `--press-time` | 300 ms | A button or a choice after a press |
| `--move-time` | 350 ms | Pages, dialogs, panels, menus, messages |
| `--grow-time` | 500 ms | Progress bars, colors of the tree |
| `--celebrate-time` | 800 ms | Results |
| `--leave-time` | 150 ms | All that closes, without a bounce |

- `app.scss` changes the animations of the Quasar components. Thus, a page needs no own code for its dialogs, menus, tabs and messages.
- Only elements that the user can click react to the mouse pointer.
- Lists do not animate when a page opens. Only an item that is added, removed or moved does.
- A celebration has no particles, sound or vibration. The final score is in the text from the start, and the number that counts is only visual.

### Pages

- `slidePages()` animates the router with the [View Transitions API](https://developer.mozilla.org/en-US/docs/Web/API/View_Transition_API). `pageDirection()` finds the direction from the order of the routes. The code of a page loads before its slide starts.
- Only the old page is a picture. The new page is live, and its content slides with the Web Animations API. The reason is that the user cannot click an element that is part of a view transition.
- An element with `data-share` moves to the element with the same name on the new page. These are the icon and the title of a concept or a subject. Only the elements of the present navigation get a `view-transition-name`, because each name must be unique.
- `morph()` moves a picture into its zoom layer and a reference into the source viewer, and back. A view transition would stop the clicks on the open layer.
- The library store keeps the last tree of each subject. Thus, the tree is there when the shared elements arrive, and the tree page can find the concepts that became available. It shows them one time.

### Reduced motion

If the system asks for reduced motion, only fades of 150 ms or less stay. The app has no own setting.

### What does not move

- The header and the footer stay in their place when the page changes. The old ones cover the old page until it is away, then they fade. A page must not get a `transform`, because its fixed header and footer would move with it.
- The focus, the texts for screen readers and the scroll position do not wait for an animation.

## Consequences

- Shared elements need Chrome 111, Firefox 144 or Safari 18. In an older browser, the new page slides in without the old one.
- A page change starts a few milliseconds later, because the browser first takes a picture of the old page. On a slow phone, this is 50 to 100 ms.
- A new route must have its place in the order of `routes.ts`.
- A test that measures a position or a size must ask for reduced motion.
