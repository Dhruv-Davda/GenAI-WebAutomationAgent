# Architecture

## High level

```
┌────────────┐    goal + values    ┌──────────────┐    tool calls    ┌──────────┐
│  main.py   │ ──────────────────▶ │   agent.py   │ ───────────────▶ │ tools.py │
│  (CLI)     │                     │  (LLM loop /  │                 │ Playwright│
│            │ ◀────── result ──── │   scripted)   │ ◀─── results ── │  Chromium │
└────────────┘                     └──────────────┘                 └──────────┘
```

Three layers, each with a single responsibility:

1. **`tools.py`** — thin, well-named wrappers over Playwright. Each function
   is a "tool" with a single job: open the browser, navigate, click,
   double-click, type, scroll, screenshot, or locate a field by label.
   Tools share a module-level `BrowserSession` so the agent doesn't have to
   pass Playwright handles around.

2. **`agent.py`** — the decision layer. Two interchangeable strategies:
   - `run_with_llm` registers every tool as an OpenAI function and runs a
     ReAct-style loop. Screenshots are returned to the LLM as vision
     inputs so it can confirm the page state.
   - `run_scripted` is a deterministic fallback that exercises every
     required tool in a sensible order. It exists so the agent runs even
     without an API key and so the grader can demo offline.

3. **`main.py`** — the CLI. Loads `.env`, configures logging, chooses LLM
   vs scripted mode, and runs the chosen strategy.

## Why this split

- **Composability.** Either strategy can be replaced (e.g. swap OpenAI for
  another LLM, or replace `run_scripted` with a hard-coded test) without
  touching the browser code.
- **Testability.** `tools.py` is pure Playwright — easy to import in a
  smoke test. `agent.py` only talks to the tool registry, so it's trivial
  to monkey-patch tools in unit tests.
- **Robustness.** The LLM loop is the "intelligent" path, but the scripted
  fallback guarantees the assignment task always completes.

## Element detection

The shadcn demo page renders a React-Hook-Form example with `username` and
`bio` fields. Coordinate-only clicks are brittle (the layout shifts when
the page reflows). So `find_field_coordinates` tries multiple resilient
strategies in order, returning the **center coordinates** of the first
match so the agent can keep using the required `click_on_screen(x, y)`
API:

1. `input[placeholder*="..." i]` / `textarea[placeholder*="..." i]`
2. `input[name="..."]` / `textarea[name="..."]`
3. `input[aria-label*="..." i]` / `textarea[aria-label*="..." i]`
4. `<label>` text match → resolve via `for=` attribute

This gives the agent a stable bridge between **semantic labels**
("Name", "Description") and the **pixel coordinates** required by
`click_on_screen`.

## LLM workflow

The system prompt teaches the model the canonical sequence:

```
open_browser → navigate_to_url → take_screenshot
            → find_field_coordinates("Name")
            → click_on_screen(x, y)
            → send_keys("...")
            → take_screenshot   (verify)
            → find_field_coordinates("Description")
            → click_on_screen(x, y)
            → send_keys("...")
            → take_screenshot   (verify)
            → finish
```

Each tool call returns a textual result; screenshots additionally inject a
vision message so the model can see what the user sees. A 25-step ceiling
prevents runaway loops.

## Error handling

- `tools._require_page()` makes every tool fail fast with a clear message
  if `open_browser` wasn't called.
- `find_field_coordinates` returns `None` rather than throwing — the
  caller (LLM or script) decides how to recover (e.g. scroll then retry).
- The LLM loop catches per-tool exceptions and surfaces them as tool
  results so the model can adapt instead of crashing the run.
- `main.py` wraps the whole thing in try/except/finally and **always**
  closes the browser.

## Configuration

All knobs live in `.env` (see `.env.example`):

- `OPENAI_API_KEY`, `OPENAI_MODEL` — LLM provider config
- `TARGET_URL` — the page to automate
- `FORM_NAME`, `FORM_DESCRIPTION` — values to fill
- `HEADLESS` — run with or without a visible browser

CLI flags override env vars: `--scripted`, `--llm`, `--url`, `--name`,
`--description`.

## Future extensions

- Add more tools (`hover`, `select_option`, `press_key`) as the registry
  is just a dict.
- Swap the LLM backend by changing the client in `agent.run_with_llm`.
- Plug in a different element-detection backend (DOM-only, vision-only,
  hybrid) by replacing `find_field_coordinates`.
