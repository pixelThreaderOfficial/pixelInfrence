# Design Booklet — LLM Inference Gateway

> **Memory Rule:** Every new page, modal, card, table, or UI component in this project MUST follow this Design Booklet. Do not invent ad-hoc styles, unlayered flat greys, or unhighlighted `<pre>` blocks.

---

## 1. Visual Identity & Aesthetic Direction

- **Character:** `exact, calm, technical, SOTA` — inspired by Linear, Vercel, Stripe Docs, and Raycast.
- **World:** Precision developer instrument panel & technical manual.
- **Core Principle:** Quiet chrome, crisp surface depth, generous whitespace, and purposeful color ONLY where it carries semantic meaning or syntax clarity.
- **CSP Invariant:** All CSS, JS, and SVG assets are strictly self-hosted (`default-src 'self'`). Never reference external Google Fonts, CDN scripts, or external stylesheets.

---

## 2. Color System (Layered Obsidian & Zinc Ramp)

Never use flat `#000` or muddy `#1e293b` everywhere. Depth comes from **4 distinct surface tiers** + **hairline borders** + **subtle top-edge inner highlights**:

| Token | Value | Usage |
|---|---|---|
| `--bg-canvas` | `#09090b` | Root viewport canvas (subtle radial ambient + dot grid on auth pages) |
| `--bg-surface` | `#111115` | Primary cards, sidebar, topbar |
| `--bg-elevated` | `#18181e` | Hover states, active nav pills, secondary buttons, table headers |
| `--bg-inset` | `#0c0c10` | Inputs, code block bodies, inset callout wells |
| `--border-subtle` | `rgba(255, 255, 255, 0.08)` | Default 1px card/panel hairlines |
| `--border-strong` | `rgba(255, 255, 255, 0.14)` | Interactive hover borders, active inputs |
| `--inner-highlight` | `inset 0 1px 0 rgba(255, 255, 255, 0.04)` | Top-edge bevel on elevated cards |

### Text Hierarchy (3 Roles)
| Token | Value | Usage |
|---|---|---|
| `--text-primary` | `#f4f4f5` | Headings, active nav labels, primary figures |
| `--text-secondary` | `#a1a1aa` | Body copy, descriptions, table cells |
| `--text-muted` | `#71717a` | Metadata, timestamps, keycaps, placeholders |

### Accent & Semantic Tokens
| Token | Value | Usage |
|---|---|---|
| `--accent` | `#6366f1` (hover `#818cf8`) | Primary CTA, active tab underline/pill, focus rings (`rgba(99,102,241,0.22)`) |
| `--success` | `#22c55e` (bg `rgba(34,197,94,0.12)`) | `200 OK`, active keys, `GET` / healthy status |
| `--info` | `#38bdf8` (bg `rgba(56,189,248,0.12)`) | `POST` method, info callouts, AAL2 pills |
| `--warning` | `#f59e0b` (bg `rgba(245,158,11,0.12)`) | Cooldowns, `429` rate limits, caution callouts |
| `--danger` | `#ef4444` (bg `rgba(239,68,68,0.12)`) | `DELETE` method, `4xx/5xx` errors, revoke actions |

---

## 3. Typography & Spacing (4px Grid)

- **UI Font:** `Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`
- **Mono Font:** `"JetBrains Mono", "Fira Code", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`
- **Weights:** `400` (body), `500` (labels/nav/buttons), `600` (headings/KPI figures). Never `700–900`.
- **Numbers:** Always `font-variant-numeric: tabular-nums` on counts, tokens, latency, status codes, and timestamps.
- **Spacing Scale:** Strictly multiples of `4px` (`4, 8, 12, 16, 20, 24, 32, 40`).
  - Sidebar width: `264px`, padding `16px`, nav row height `34px`, gap `2px–4px`.
  - Cards: `20px–24px` padding, `12px` radius (`--radius-lg`).
  - Controls (buttons, inputs, tabs): `8px` radius (`--radius-md`), `36px–40px` height.
  - Keycaps & badges: `6px` radius (`--radius-sm`).

---

## 4. Syntax-Highlighted Code Blocks (Mandatory)

Never render raw monochrome `<pre>` blocks. Every code block MUST:
1. Use a dedicated header bar (`#14141a`) with language label + optional filename/endpoint + one-click `Copy` button (`"Copied"` feedback, no exclamation marks).
2. Render inside an inset `#0c0c10` well with `13px` mono font, `1.65` line-height, and `16px` padding.
3. Tokenize syntax safely via `GatewayUI.highlightCode(code, lang)` (DOM `createElement` + `textContent`, **zero `innerHTML`**) using these token classes:
   - `.tok-keyword` (`#c4b5fd`) — `import`, `from`, `const`, `await`, `async`, `return`, `def`, `curl`
   - `.tok-string` (`#86efac`) — quoted strings & URLs
   - `.tok-key` (`#7dd3fc`) — JSON keys, CLI flags (`-X`, `-H`, `-d`), object properties
   - `.tok-number` (`#fdba74`) — numbers, `true`, `false`, `null`, `None`
   - `.tok-method` (`#f472b6`) — HTTP methods (`GET`, `POST`, `DELETE`) & function calls
   - `.tok-comment` (`#71717a`) — `# ...` and `// ...` comments

---

## 5. Multi-View Documentation & Navigation Architecture

- **Never dump all documentation onto one giant scrolling page.**
- `/docs` uses a **3-column SOTA Docs Shell**:
  1. **Left Sidebar (`264px`, sticky):** Fuzzy search (`/` shortcut, `Esc` clear, `Enter` jump), categorized section navigation (clicking switches the active view via `#section-id` hash), and live provider slot status dots.
  2. **Center Reading Canvas (`max-width: 820px`):** Breadcrumb, single active section page, callouts, endpoint cards, parameter tables, syntax-highlighted tabbed code workbench, and **Previous / Next** page footer navigation.
  3. **Right "On this page" Rail (`200px`, sticky):** Sub-headings and endpoints for the currently active section.
- **Unified App Topbar:** Every authenticated page (`/dashboard`, `/snapshot`, `/debug`, `/docs`) shares the exact same topbar height, brand mark, pill navigation (with `.active` highlight on the current route), and `Sign Out` button.

---

## 6. Motion & Page Transitions

- **Cross-Document MPA Transitions:** `@view-transition { navigation: auto; }` with `::view-transition-old(root)` / `::view-transition-new(root)` (`200ms cubic-bezier(0.22, 1, 0.36, 1)`).
- **In-Page View Transitions:** Section switches, tab switches, and search results animate with `opacity` + `translateY(6px)` over `180ms cubic-bezier(0.22, 1, 0.36, 1)`.
- **Discipline:** Transition only named GPU-composited properties (`opacity`, `transform`, `background-color`, `border-color`, `color`). Never `transition-all`. Always respect `@media (prefers-reduced-motion: reduce)`.

---

## 7. Security & DOM Safety Invariant

- Never use `innerHTML`, `outerHTML`, or `insertAdjacentHTML` with dynamic data.
- Build all dynamic DOM nodes with `document.createElement`, `textContent`, and `replaceChildren`.
