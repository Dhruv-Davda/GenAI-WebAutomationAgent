# Website Automation Agent (Assignment 04)

An intelligent browser-automation agent that navigates to a target URL,
identifies form elements, and fills them out — a mini version of tools like
[browser-use](https://github.com/browser-use/browser-use).

The agent is built on **Python + Playwright**, with an optional
**OpenAI function-calling loop** that lets an LLM choose which tool to call
next based on screenshots and tool results.

---

## What it does

By default the agent:

1. Opens a Chromium browser.
2. Navigates to `https://ui.shadcn.com/docs/forms/react-hook-form`.
3. Locates the **Name** (`username`) and **Description** (`bio`) fields.
4. Fills both with configurable values.
5. Captures screenshots at every meaningful step.

---

## Required tools (all implemented)

| Tool                       | Where                              |
| -------------------------- | ---------------------------------- |
| `open_browser`             | [tools.py](tools.py)               |
| `navigate_to_url`          | [tools.py](tools.py)               |
| `take_screenshot`          | [tools.py](tools.py)               |
| `click_on_screen(x, y)`    | [tools.py](tools.py)               |
| `double_click(x, y)`       | [tools.py](tools.py)               |
| `send_keys(text)`          | [tools.py](tools.py)               |
| `scroll(direction,amount)` | [tools.py](tools.py)               |
| `find_field_coordinates`   | helper for intelligent detection   |

---

## Project layout

```
.
├── main.py              # CLI entry point
├── agent.py             # LLM-driven loop + scripted fallback
├── tools.py             # Playwright tool implementations
├── requirements.txt
├── .env.example
├── ARCHITECTURE.md
└── screenshots/         # populated at runtime
```

---

## Setup

```bash
# 1. Create a virtual env (recommended)
python3 -m venv .venv
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Install Playwright browsers
playwright install chromium

# 4. Configure environment
cp .env.example .env
# edit .env and set OPENAI_API_KEY if you want the LLM-driven mode
```

---

## Run

```bash
# Auto-detects mode: LLM if OPENAI_API_KEY is set, else scripted
python main.py

# Force the deterministic scripted plan (no API key needed)
python main.py --scripted

# Force the LLM-driven agent loop
python main.py --llm

# Override values inline
python main.py --name "Ada Lovelace" --description "First programmer."
```

You can also set `HEADLESS=true` in `.env` to run without a visible window.

---

## Modes

### Scripted mode (no API key needed)

A deterministic plan that:

- opens the browser, navigates, scrolls
- uses `find_field_coordinates` to locate each input
- clicks at the returned `(x, y)`, then `send_keys`
- screenshots before/after each fill

This exercises **every required tool** and is the recommended way to demo
the assignment if you don't want to spend API credits.

### LLM mode (OpenAI function-calling)

`agent.run_with_llm` registers every tool as an OpenAI function and runs a
ReAct-style loop:

1. Model picks a tool + arguments.
2. We execute the tool and return the result.
3. After `take_screenshot`, we also feed the image back as a vision input so
   the model can verify the page state.
4. The loop ends when the model calls the `finish` tool.

---

## Logging

Everything is logged to stdout with timestamps:

```
23:14:02 [INFO] main: Target URL : https://ui.shadcn.com/docs/forms/react-hook-form
23:14:02 [INFO] main: Mode       : scripted
23:14:02 [INFO] agent.tools: Launching browser (headless=False)
23:14:05 [INFO] agent.tools: Navigating to https://ui.shadcn.com/...
23:14:08 [INFO] agent.tools: Screenshot saved -> screenshots/01_loaded.png
...
```

Screenshots from each run land in `screenshots/`.

---

## Error handling

- Every tool requires an open browser; calling them otherwise raises a clear
  `RuntimeError`.
- `find_field_coordinates` tries placeholder, name, aria-label, and
  `<label for=...>` strategies in order and returns `None` if nothing
  matches — the scripted plan scrolls and retries.
- The LLM loop catches and reports per-tool exceptions back to the model so
  it can recover.
- A 25-step ceiling prevents runaway loops.

---

## Evaluation mapping

| Criterion           | Where to look                                                                |
| ------------------- | ---------------------------------------------------------------------------- |
| Functionality       | `python main.py` fills both fields and screenshots prove it                   |
| Code quality        | Modular: `tools.py` / `agent.py` / `main.py` with docstrings                  |
| Agent intelligence  | LLM tool-loop + multi-strategy element detection in `find_field_coordinates` |
| Error handling      | Try/except around every tool call, clear messages, retries on scroll         |
| Documentation       | This README + `ARCHITECTURE.md` + inline comments                            |
