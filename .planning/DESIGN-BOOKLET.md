# Design Booklet — LLM Inference Gateway

> **Memory Rule:** Every UI page, modal, card, table, and code block in this project MUST follow this Design Booklet.

---

## 1. Visual Philosophy (Linear / Stripe / Notion Craft)

- **Character:** `exact, architectural, calm, fast` — built for engineers who live in terminals and docs.
- **No Gradients Everywhere:** Never wash backgrounds in purple/blue neon blobs or gradient cards. Depth comes from **4 deliberate obsidian surface steps**, **hairline borders**, and **machined top-edge specular highlights** (`inset 0 1px 0 rgba(255,255,255,0.045)`).
- **Double-Bezel Hardware Housing:** High-focus surfaces (auth cards, command palette, code workbenches) use nested concentric radii (`outer radius = inner radius + padding`).

---

## 2. Typography (Google Fonts)

- **CSP Allowance:** `style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com;`
- **UI & Headings:** `'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif` (weights `400`, `500`, `600`, `700`). Headings use tight negative tracking (`-0.025em`). Prose line length capped at `72ch`.
- **Code, Endpoints, KPIs & Keycaps:** `'JetBrains Mono', ui-monospace, SFMono-Regular, monospace` (weights `400`, `500`).
- **Numbers:** Always `font-variant-numeric: tabular-nums` on counts, tokens, latency, status codes, line numbers, and timestamps.

---

## 3. Color System (60-30-10 Monochrome + Single Signal)

| Token | Hex / Value | Role |
|---|---|---|
| `--bg-canvas` | `#0A0B0D` | Root viewport canvas (no pure `#000` halation, no gradient noise) |
| `--bg-surface` | `#111216` | Primary cards, sidebars, reading containers |
| `--bg-elevated` | `#17191F` | Table headers, hover surfaces, secondary controls |
| `--bg-inset` | `#0C0D10` | Inputs, code block bodies, inset callout wells |
| `--border-subtle` | `rgba(255, 255, 255, 0.065)` | Default 1px hairline dividers |
| `--border-strong` | `rgba(255, 255, 255, 0.12)` | Interactive hover borders & active housings |
| `--inner-highlight` | `inset 0 1px 0 rgba(255, 255, 255, 0.045)` | Specular top bevel |
| `--text-primary` | `#F3F4F6` | Headings, active labels, KPI numbers |
| `--text-secondary` | `#9CA3AF` | Body copy, descriptions, table cells |
| `--text-muted` | `#6B7280` | Meta, timestamps, keycaps, line numbers |
| `--accent` | `#5E6AD2` (hover `#707CE0`) | **Single accent (<10% pixels):** primary CTAs, active nav bar, focus rings |

### Semantic Status Tokens (Toned for Dark Surfaces)
- **Success / GET / Active:** `#34D399` (`rgba(52, 211, 153, 0.10)`)
- **Info / POST / AAL2:** `#60A5FA` (`rgba(96, 165, 250, 0.10)`)
- **Warning / Cooldown / 429:** `#FBBF24` (`rgba(251, 191, 36, 0.10)`)
- **Danger / DELETE / Error:** `#F87171` (`rgba(248, 113, 113, 0.10)`)

---

## 4. Purposeful Motion Philosophy (Kowalski / Freiberg)

- **Frequency Dictates Motion:** High-velocity actions (fuzzy search typing, sidebar filtering, dropdown toggles) respond **immediately** (`0ms–120ms`). Motion never delays work.
- **Where Motion Earns Its Place:**
  - **Cross-Page View Transitions:** `@view-transition { navigation: auto; }` (`160ms cubic-bezier(0.22, 1, 0.36, 1)` opacity + `3px` vertical settle).
  - **Command Palette (`⌘K`):** `130ms` `scale(0.985) translateY(-4px)` -> `scale(1) translateY(0)`.
  - **Tactile Feedback:** Buttons press with `transform: scale(0.98)`; Copy button morphs icon + `"Copied"` state cleanly.
- **Performance Rule:** Animate ONLY `transform` and `opacity` (plus `background-color`, `border-color`, `color`). Never `transition-all`. Always honor `prefers-reduced-motion: reduce`.

---

## 5. Syntax-Highlighted Code Workbench (Mandatory)

- Every code block renders via `GatewayUI.highlightCode(code, lang, { lineNumbers: true })` (DOM `createElement` + `textContent`, **zero `innerHTML`**):
  - `.tok-keyword` (`#C084FC`), `.tok-string` (`#6EE7B7`), `.tok-key` (`#7DD3FC`), `.tok-number` (`#FDBA74`), `.tok-method` (`#F472B6`), `.tok-comment` (`#525866`), `.code-ln` (`#3F4451`, `user-select: none`).

---

## 6. Unified Shell & Multi-View `/docs`

- **Top Header (`56px` sticky):** Brand mark + title + segmented horizontal nav (`Dashboard`, `Snapshot`, `Debug`, `Docs`) with active bottom indicator + utility actions.
- **Multi-View `/docs`:** 3-column workspace (`256px` categorized sidebar + `780px` reading canvas with live snippet personalizer, parameter rows, line-numbered code workbench, Prev/Next cards + `208px` right "On this page" `IntersectionObserver` scroll-spy) + `⌘K` fuzzy Command Palette.
