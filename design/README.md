# Panou ecrane campus: design prototype

Interactive design prototype of the control panel for the university's digital signage (14 mini PCs + TVs).
Exported from the Claude Design canvas "Panou ecrane campus". The interface is in Romanian and uses the NXS Liquid Glass design system.

## What's inside

```
project/
  canvas.json                 canvas layout: the two frames and the design system record
  Main.dc.html                the whole app: sign-in, Ecrane, Media, Playlisturi, playlist editor, Programări, sheets
  Phone.dc.html               the same app shown at phone width (390×844); imports Main
  app.css                     the panel's own layout and pieces, built from NXS tokens
  nxs-tokens.css              NXS tokens as CSS variables + @font-face for Plus Jakarta Sans
  ds/nxs/
    tokens.json               NXS Liquid Glass tokens (colors, type, spacing, radii, shadows)
    components/bundle.js      NXS React components (window.NXS: Button, Sheet, Select, Pill…)
    components/bundle.css     NXS component styles
    fonts/                    Plus Jakarta Sans 300–700 (woff2)
```

## Screens and flow

Upload media → create playlist → select TVs → play now or schedule.

- **Sign-in:** username + password, show/hide password, empty-field errors. In the prototype any values work.
- **Ecrane (Dashboard):** 14 TV cards (name, location, connected/disconnected, live preview of what plays). Tap to select one, several or all; the bottom bar offers "Alege ce rulează", "Oprește" and "Deselectează".
- **Media:** drag-and-drop or file picker upload (real files get a real preview), large preview, rename, delete (warns which playlists use the file).
- **Playlisturi:** list with where each one plays; the editor has a name field, drag-to-reorder rows (plus up/down buttons), per-image duration, videos play in full, add from library, automatic loop.
- **Pornește pe ecrane:** one sheet: playlist → TVs → "Pornește acum" or "Programează" (dates, optional end date, weekdays, hours). Scheduling is optional.
- **Programări:** "Rulează acum" and "Urmează", each with "Modifică" and "Oprește" / "Anulează".

Simulated clock: Monday, 7 December 2026, 10:24. All data (devices, media, playlists, schedules) is the `seed()` function at the bottom of `Main.dc.html`; schedule logic is in `isActive()` and `nextStart()`.

## Running it

The `.dc.html` files are Claude Design canvas components. They need the canvas runtime (`support.js`, provided by Claude Design and not part of this export), so opening them directly in a browser will not render the app. Use them as the reference spec: markup, behaviour, copy and data model, when building the real web app in Claude Code. `app.css`, `nxs-tokens.css` and the `ds/nxs` files can be reused as they are.

Responsive breakpoints: ≤1100px the sidebar becomes a bottom tab bar; ≤720px phone layout (sheets dock at the bottom, buttons go full width).
