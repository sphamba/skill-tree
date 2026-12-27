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
| `--wave-time` | 600 ms | A color that runs along the lines of the tree |
| `--celebrate-time` | 800 ms | Results, and the concepts that become available |
| `--leave-time` | 150 ms | All that closes, without a bounce |

- `app.scss` changes the animations of the Quasar components. Thus, a page needs no own code for its dialogs, menus, tabs and messages.
- Only elements that the user can click react to the mouse pointer.
- Lists do not animate when a page opens. Only an item that is added, removed or moved does.
- A celebration has no particles, sound or vibration. The final score is in the text from the start, and the number that counts is only visual.

### Pages

- `slidePages()` animates the router with the [View Transitions API](https://developer.mozilla.org/en-US/docs/Web/API/View_Transition_API). `pageDirection()` finds the direction from the order of the routes. The code of a page loads before its slide starts.
- Only the old page is a picture. The new page is live, and its content slides with the Web Animations API. The reason is that the user cannot click an element that is part of a view transition.
- No element moves from its place on the old page to a place on the new page. The title and the icon in the header change with a fade.
- `morph()` moves a picture into its zoom layer and back. A view transition would stop the clicks on the open layer.
- The library store keeps the last tree of each subject. Thus, a page can show the tree and the titles immediately, and the tree page can find what changed. If the learner did not open the tree before the exercises, the exercise page keeps the tree that it loads first.

### Completion of a concept

The first time that the learner sees the tree after a completion, the tree shows the change part by part. It starts when the page is at its place and the new tree is there. Until its part, each element keeps its old look.

| Start | Part |
| --- | --- |
| 0 s | A disc of the theme color fills the circle from its center. The number of exercises fades out. |
| 0.5 s | The circle has a small bounce. The new color and width run along the lines that change, from the completed concept to the other end. |
| 1.1 s | The unlocked concepts and all other lines that change fade to their new look. The locks shrink away, and the concepts jump. |
| 1.9 s | The tree moves to the next concept. |

- `treeChange()` in `src/tree.ts` finds the change between two trees. If the learner completed more than one concept, only the last completion has an animation. The library store keeps the order of the exercises that the learner passed.
- The page does not open the completed concept, because its drawer or its highlighted lines would hide the change. An exercise that does not complete the concept opens it.
- On a phone, a small circle shows a concept that is unlocked in a different theme. If the tree then moves to this theme, the lines and the concept show their change there.
- A pointer, the wheel, a key or the browser history before the end cancels the move, but not the colors.
- A mask uncovers the new line above the old line. An animation of the dashes would move the dots.
- The results of a first completion lead to the tree. They propose the next concept only after the tree showed the completion.
- A concept that becomes available for another reason, for example a correction, uses only the third part.

### Reduced motion

If the system asks for reduced motion, only fades of 150 ms or less stay. After a completion, the tree has its new colors immediately and opens at the next concept. The app has no own setting.

### What does not move

- The header and the footer stay in their place when the page changes. The old ones cover the old page until it is away, then they fade. A page must not get a `transform`, because its fixed header and footer would move with it.
- The focus, the texts for screen readers and the scroll position do not wait for an animation.

## Consequences

- The slide of the old page needs Chrome 111, Firefox 144 or Safari 18. In an older browser, the new page slides in without the old one.
- A page change starts a few milliseconds later, because the browser first takes a picture of the old page. On a slow phone, this is 50 to 100 ms.
- A new route must have its place in the order of `routes.ts`.
- A test that measures a position or a size must ask for reduced motion.
