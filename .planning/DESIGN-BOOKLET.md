# Design Booklet — pixelInfrence

> **Memory Rule:** Every UI page, modal, card, table, and code block in **pixelInfrence** MUST follow this Design Booklet.

---

## 1. Brand & Visual Philosophy (Dual-Theme: Crisp Light & Architectural Dark)

- **Brand Name:** `pixelInfrence`
- **Dual Theme (`data-theme="light"` | `data-theme="dark"`):** Users switch seamlessly from any header (persisted in `localStorage` under `gw_theme`, applied in `<head>` before paint to avoid FOUC).
- **Light Theme:** `--bg-canvas: #F6F7FB`, `--bg-surface: #FFFFFF`, `--bg-elevated: #EEF0F7`, `--bg-inset: #F1F3F9`, `--text-primary: #11132A`, `--text-secondary: #434865`, `--text-muted: #6C7290`, `--accent: #181B4B`, `--accent-link: #4F46E5`.
- **Dark Theme:** `--bg-canvas: #0A0B0D`, `--bg-surface: #111216`, `--bg-elevated: #17191F`, `--bg-inset: #0C0D11`, `--text-primary: #F3F4F6`, `--text-secondary: #B4BAC7`, `--text-muted: #8B92A1`, `--accent: #5E6AD2`.
- **Code Workbench (Always Dark `#0F1322`):** Renders in a high-contrast `#0F1322` frame with line numbers and syntax highlighting in both themes.

---

## 2. Exact 3-Font System & Unified Gutters

- **Titles & Headings (`--font-display`):** `'Space Grotesk', sans-serif` (weights `500, 600, 700`) for `h1, h2, h3, h4, .brand-title`.
- **Paragraphs & UI Body (`--font-sans`):** `'Plus Jakarta Sans', sans-serif` (weights `400, 500, 600`) for prose, labels, tables, buttons.
- **Monospace (`--font-mono`):** `'Cascadia Code', ui-monospace, monospace` (weights `400, 500`) for code blocks, paths, keycaps, badges, and `tabular-nums` figures.
- **Exact Gutter Alignment:** `.app-header-inner`, `.container`, and `.docs-shell` share `max-width: 1360px` and `padding-inline: 24px`.

---

## 3. Icons, Zero Box-in-Box & Smooth Minimal Motion (`/unslop`)

- **Zero Box-in-Box Rule (Mandatory):** Never wrap a `.table-wrap`, `.code-block-wrap`, `.stats-grid`, `.health-grid`, or `.error-card` list inside an outer `.card` or `.docs-card`. Place `.section-header` directly on the page canvas (`<section class="page-section">` / `<section class="docs-block">`) above **one** clean surface. Only standalone interactive forms (like Create API Key, 2FA Enrollment, or Auth) sit inside a `.card`.
- **Consistent Line Icons:** `16px` (`stroke-width: 1.5`) inline SVGs in fixed `16px` slots with `10px` label gaps in sidebar nav, callouts, and `28×28` icon-only copy buttons (`title="Copy"`). Zero emoji, zero redundant `[icon] Copy` text+icon clutter.
- **Written Documentation First:** Every `/docs` section pairs long-form editorial prose (`guides`, `70ch` max line length, borderless section flow) with collapsible animated endpoint accordions (`grid-template-rows: 0fr -> 1fr` over `220ms cubic-bezier(0.22, 1, 0.36, 1)`) and full-width code workbenches.
- **Cache Busting:** Always version static assets (`/static/styles.css?v=10`, `/static/app.js?v=5`) and serve `/static/*` with `Cache-Control: no-cache, must-revalidate`.
