# Frontend map

`index.html` owns the markup, application state, and shared UI actions. Keep it
as the composition layer; new feature behavior belongs in a focused file here.

- `styles.css` — app-specific styles (Tailwind remains loaded by the page).
- `chat.js` — chat drawer, message rendering, optimistic sends, Realtime, and
  polling fallback.

Feature modules receive only the dependencies they need through
`window.Clementine`, declared near the end of `index.html`. They expose their
public actions under their own namespace (for example, `ClementineChat`). This
keeps cross-feature coupling explicit and avoids duplicating application state.

Before moving another feature, keep its DOM IDs in the page and move its state,
event listeners, and rendering helpers together. Validate both the inline
script and every new module with Node syntax checks.
