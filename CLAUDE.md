# CLAUDE.md

Guidance for AI agents working on Invio (Flask inventory app).

## Secrets & environment files (strict)

- **Never read, open, print, summarize, copy, commit, or include `.env` (or any `.env.*`) in any output, prompt, log, or document.** This includes `.env`, `.env.local`, `.env.development`, `.env.test`, `.env.production`.
- Never paste secret values (API keys, `SECRET_KEY`, DB URLs, SMTP credentials, tokens) into code, docs, commit messages, or chat.
- Read config through `os.environ` / `app/config` only. Document variable **names** (never values) in `README.md` or a `.env.example` with placeholders.
- `.env` must stay listed in `.gitignore`. Never `git add -f` it. If it appears in `git status` as tracked or staged, stop and tell the user.
- Do not upload `.env` or files containing secrets to any external service or artifact.
- Also keep out of output/commits: `*.db`, `*.sqlite*`, `instance/`, `.vercel`, logs.

## Project layout

- `app/controllers/` routes, `app/services/` business logic, `app/templates/` Jinja views, `app/static/css/style.css` the single stylesheet.
- Keep logic in services, not in templates or route handlers.

## UI rules

**Stack:** Bootstrap 5.3.2, Font Awesome 6.5 icons, Geist / Geist Mono fonts. All templates extend `base.html`.

**Design tokens:** use the CSS variables in `style.css` (`--brand`, `--surface`, `--border`, `--ink`, `--text`, `--muted`, `--success/--warning/--danger/--info` and their `-soft`/`-ink` pairs, `--radius*`, `--shadow*`, `--ring`). Do not hardcode hex colors, radii, or shadows in templates or new CSS.

**Theming:** light and dark must both work (`data-bs-theme`). Any new component must be checked in both. Never assume a white background.

**Style placement:** no inline `style=""` except for truly dynamic values (e.g. chart/progress widths). Put shared styles in `style.css`; page-specific ones in `{% block extra_css %}`. Prefer Bootstrap utilities and existing component classes before writing new CSS.

**Consistency:**
- Reuse existing patterns: sidebar nav entries (add to the `nav` list in `base.html`), page headers, cards, tables, badges, buttons, forms (`auth/_field.html` for fields), flash messages (`flashes()` macro).
- Status colors carry meaning: success = healthy/in stock, warning = low stock/pending, danger = out of stock/error, info = neutral notices. Do not repurpose them.
- Typography: Geist for text, Geist Mono for numbers, SKUs, and IDs. Base size is 0.875rem.
- Icons: Font Awesome only; pair with text or `aria-label`.
- New pages: set `{% block title %}`, mark the active nav item, and keep breadcrumbs working.

**Accessibility:** semantic elements, labels on every input, visible focus (`--ring`), `aria-label` on icon-only buttons, sufficient contrast, never convey state by color alone.

**Responsive:** must work from mobile width up; tables wrap in `.table-responsive`; sidebar collapses on small screens and via the toggle. Test the collapsed sidebar state too.

**Behavior:**
- Destructive actions (delete, cancel PO) require a confirmation.
- Forms: CSRF token, server-side validation, inline error messages, flash feedback after submit.
- Empty states: show a short message and a primary action, not a blank table.
- Escape user content (rely on Jinja autoescape; avoid `|safe` on user input).
- No new frontend frameworks or build steps without asking; load libraries from the existing CDNs.

**Don't:** redesign existing layout/branding unprompted, add emoji to the UI, or leave debug text or placeholder lorem ipsum.

## Workflow

- Run the app and verify UI changes in the browser (light + dark, desktop + mobile) before calling them done.
- Keep changes minimal and scoped; do not refactor unrelated code.
- Commit only when asked. Never commit secrets.
- Commit messages are a single line (subject only, no body). Never add a `Co-Authored-By` line or any Claude/AI attribution to commits or PR descriptions.
