"""
Browser automation tools.

Each function here is a "tool" that the agent can call. The tools wrap
Playwright primitives so the LLM-driven agent loop has a small, predictable
surface area.
"""

from __future__ import annotations

import base64
import logging
import os
import time
from pathlib import Path
from typing import Optional

from playwright.sync_api import Browser, Page, Playwright, sync_playwright

logger = logging.getLogger("agent.tools")

SCREENSHOT_DIR = Path(__file__).parent / "screenshots"
SCREENSHOT_DIR.mkdir(exist_ok=True)


class BrowserSession:
    """Holds the Playwright objects for the running session."""

    def __init__(self) -> None:
        self._pw: Optional[Playwright] = None
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None

    def is_open(self) -> bool:
        return self.page is not None


session = BrowserSession()


def open_browser(headless: bool = False) -> str:
    """Initialize and launch a Chromium browser instance."""
    if session.is_open():
        return "Browser already open."

    logger.info("Launching browser (headless=%s)", headless)
    session._pw = sync_playwright().start()
    session.browser = session._pw.chromium.launch(headless=headless)
    context = session.browser.new_context(viewport={"width": 1280, "height": 800})
    session.page = context.new_page()
    return "Browser opened."


def navigate_to_url(url: str) -> str:
    """Direct the browser to a specific URL and wait for load."""
    _require_page()
    logger.info("Navigating to %s", url)
    session.page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    # shadcn docs are JS-heavy; give it a beat for the form to render
    session.page.wait_for_load_state("networkidle", timeout=30_000)
    return f"Navigated to {url}"


def take_screenshot(name: Optional[str] = None) -> dict:
    """Capture the current state of the browser window.

    Returns the saved path and a base64 payload the LLM can consume as an
    image input.
    """
    _require_page()
    fname = name or f"shot_{int(time.time() * 1000)}.png"
    path = SCREENSHOT_DIR / fname
    session.page.screenshot(path=str(path), full_page=False)
    logger.info("Screenshot saved -> %s", path)
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return {"path": str(path), "base64": b64}


def click_on_screen(x: int, y: int) -> str:
    """Perform a mouse click at the given viewport coordinates."""
    _require_page()
    logger.info("Click at (%d, %d)", x, y)
    session.page.mouse.click(x, y)
    return f"Clicked at ({x}, {y})"


def double_click(x: int, y: int) -> str:
    """Perform a double-click at the given viewport coordinates."""
    _require_page()
    logger.info("Double-click at (%d, %d)", x, y)
    session.page.mouse.dblclick(x, y)
    return f"Double-clicked at ({x}, {y})"


def send_keys(text: str) -> str:
    """Type text into whichever element currently has focus."""
    _require_page()
    logger.info("Typing %d characters", len(text))
    session.page.keyboard.type(text, delay=20)
    return f"Typed {len(text)} characters"


def scroll(direction: str = "down", amount: int = 400) -> str:
    """Scroll the page. direction: 'up' or 'down'. amount: pixels."""
    _require_page()
    delta = amount if direction == "down" else -amount
    session.page.mouse.wheel(0, delta)
    logger.info("Scrolled %s by %d px", direction, amount)
    return f"Scrolled {direction} by {amount}px"


# --- helpers used by the agent for intelligent element detection ---------


def find_field_coordinates(label_or_placeholder: str) -> Optional[dict]:
    """Locate an input/textarea by visible label or placeholder text.

    Returns the center coordinates of the element so the agent can use
    `click_on_screen` consistently with its other tools.
    """
    _require_page()
    needle = label_or_placeholder.lower()

    # Try a few resilient strategies in order.
    candidates = [
        f'input[placeholder*="{label_or_placeholder}" i]',
        f'textarea[placeholder*="{label_or_placeholder}" i]',
        f'input[name="{label_or_placeholder.lower()}"]',
        f'textarea[name="{label_or_placeholder.lower()}"]',
        f'input[aria-label*="{label_or_placeholder}" i]',
        f'textarea[aria-label*="{label_or_placeholder}" i]',
    ]
    for selector in candidates:
        try:
            el = session.page.query_selector(selector)
            if el and el.is_visible():
                box = el.bounding_box()
                if box:
                    return {
                        "selector": selector,
                        "x": int(box["x"] + box["width"] / 2),
                        "y": int(box["y"] + box["height"] / 2),
                    }
        except Exception:
            continue

    # Label-based fallback: find a <label> whose text contains the needle,
    # then resolve the associated control via the `for` attribute.
    try:
        labels = session.page.query_selector_all("label")
        for label in labels:
            text = (label.inner_text() or "").strip().lower()
            if needle in text:
                for_attr = label.get_attribute("for")
                if for_attr:
                    el = session.page.query_selector(f'#{for_attr}')
                    if el and el.is_visible():
                        box = el.bounding_box()
                        if box:
                            return {
                                "selector": f"#{for_attr}",
                                "x": int(box["x"] + box["width"] / 2),
                                "y": int(box["y"] + box["height"] / 2),
                            }
    except Exception as exc:
        logger.debug("Label lookup failed: %s", exc)

    return None


def close_browser() -> str:
    """Tear down the browser session."""
    if not session.is_open():
        return "Browser not open."
    try:
        session.browser.close()
    finally:
        if session._pw:
            session._pw.stop()
    session.page = None
    session.browser = None
    session._pw = None
    return "Browser closed."


def _require_page() -> None:
    if not session.is_open():
        raise RuntimeError("Browser not open. Call open_browser() first.")
