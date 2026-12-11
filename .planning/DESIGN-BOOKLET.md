# Design Booklet — LLM Inference Gateway

> **Memory Rule:** Every UI page, modal, card, table, and code block in this project MUST follow this Design Booklet.

---

## 1. Visual Philosophy (Dual-Theme: Crisp Light & Architectural Dark)

- **Dual Theme (`data-theme="light"` | `data-theme="dark"`):** Users can switch seamlessly between Light and Dark themes from any page header (persisted in `localStorage` under `gw_theme`, applied in `<head>` before paint to avoid FOUC).
- **Light Theme (Inspired by Stripe Docs & Modern Product Docs):**
  - `--bg-canvas`: `#F6F7FB` (soft cool-slate off-white, zero harsh `#FFF` glare)
  - `--bg-surface`: `#FFFFFF` (crisp elevated cards with `1px solid rgba(17, 19, 42, 0.08)` and ultra-soft shadow `0 1px 3px rgba(17, 19, 42, 0.04)`)
  - `--bg-elevated`: `#EEF0F7`
  - `--bg-inset`: `#F1F3F9`
  - `--text-primary`: `#11132A` (deep navy-ink)
  - `--text-secondary`: `#4B506B`
  - `--text-muted`: `#727792`
  - `--accent`: `#181B4B` / `#4F46E5` (crisp deep indigo CTA & active states)
- **Dark Theme (Linear / Vercel Obsidian):**
  - `--bg-canvas`: `#0A0B0D`, `--bg-surface`: `#111216`, `--bg-elevated`: `#17191F`, `--bg-inset`: `#0C0D10`
  - `--text-primary`: `#F3F4F6`, `--text-secondary`: `#B0B7C3`, `--text-muted`: `#8B92A1`
  - `--accent`: `#5E6AD2`
- **Stripe Code Workbench (Always Dark `#0F1322`):** In BOTH light and dark themes, code blocks render inside a high-contrast `#0F1322` terminal frame with `#171C30` header bar, line numbers, and syntax highlighting so code is crisp and unmistakable.

---

## 2. Unified Gutter & Layout Grid (Mandatory)

- **Exact Gutter Alignment:** `.app-header-inner`, `.container`, and `.docs-shell` MUST share the exact same `max-width: 1360px` and `padding-inline: 24px`. The left edge of the brand mark and the right edge of `Sign Out` must align pixel-for-pixel with the page content below.
- **Google Fonts:** `Plus Jakarta Sans` (`400, 500, 600, 700`) + `JetBrains Mono` (`400, 500`), `tabular-nums` on all numbers, codes, timestamps, and line numbers.

---

## 3. Hero Banners & Collapsible Single-Column Docs

- **Hero Headers:** `/docs` Overview features a 2-column hero (bold display headline, summary, primary action, and live gateway integration card). Console pages (`/dashboard`, `/snapshot`, `/debug`) feature clean editorial hero strips with live status context.
- **Spacious Reading Canvas & Collapsible Endpoints (`/docs`):** `/docs` uses a `248px` left sidebar plus a **single-column reading canvas** (never a cramped 2-column split inside content). Multi-endpoint sections render as clean **collapsible endpoint accordions** with `Expand all / Collapse all` controls so dense sections (`Authentication`, `Operations`) stay calm, scannable, and unclipped.
- **Cache Busting:** Always version static asset URLs (`/static/styles.css?v=5`, `/static/app.js?v=4`) and serve `/static/*` with `Cache-Control: no-cache, must-revalidate`.
