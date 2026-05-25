"""
LLM-driven automation agent.

The agent receives a goal in natural language, decides which tool to call
next, executes it, observes the result (including screenshots), and repeats
until the goal is complete.

The LLM is used to:
  1. Plan the high-level steps.
  2. Pick the next tool + arguments at each step.
  3. Inspect the screenshot (vision) to verify the form filled correctly.

If no OPENAI_API_KEY is configured, the agent falls back to a deterministic
scripted plan that still exercises every required tool.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Callable

from openai import OpenAI

import tools

logger = logging.getLogger("agent")


# ----- Tool registry exposed to the LLM ----------------------------------

TOOL_REGISTRY: dict[str, Callable] = {
    "open_browser": tools.open_browser,
    "navigate_to_url": tools.navigate_to_url,
    "take_screenshot": tools.take_screenshot,
    "click_on_screen": tools.click_on_screen,
    "double_click": tools.double_click,
    "send_keys": tools.send_keys,
    "scroll": tools.scroll,
    "find_field_coordinates": tools.find_field_coordinates,
}

OPENAI_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "open_browser",
            "description": "Launch a Chromium browser. Call this first.",
            "parameters": {
                "type": "object",
                "properties": {"headless": {"type": "boolean"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "navigate_to_url",
            "description": "Navigate the browser to a URL.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_screenshot",
            "description": "Capture the current viewport. Returns a path; the image is also fed back to you as a vision input.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_field_coordinates",
            "description": "Locate a form field by its visible label or placeholder. Returns center (x,y) coordinates suitable for click_on_screen.",
            "parameters": {
                "type": "object",
                "properties": {"label_or_placeholder": {"type": "string"}},
                "required": ["label_or_placeholder"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "click_on_screen",
            "description": "Mouse-click at viewport coordinates.",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                },
                "required": ["x", "y"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "double_click",
            "description": "Double-click at viewport coordinates.",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                },
                "required": ["x", "y"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_keys",
            "description": "Type text into the focused element.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "scroll",
            "description": "Scroll the page up or down by N pixels.",
            "parameters": {
                "type": "object",
                "properties": {
                    "direction": {"type": "string", "enum": ["up", "down"]},
                    "amount": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "Call this when the goal has been achieved.",
            "parameters": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
            },
        },
    },
]


SYSTEM_PROMPT = """You are a careful web-automation agent.

You control a Chromium browser through a fixed set of tools. Your job is to
accomplish the goal the user gives you by calling tools one at a time.

Guidance:
- Always open the browser, then navigate, then take a screenshot to ground
  your decisions.
- To fill a field, first call `find_field_coordinates` with the field's label
  (e.g. "Name", "Description"). Then `click_on_screen` at the returned (x,y),
  then `send_keys` with the text to type.
- After filling each field, take a screenshot to verify the value appears.
- When the form is filled, call the `finish` tool with a short summary.
- Never invent coordinates. Use `find_field_coordinates` to discover them.
"""


def run_with_llm(goal: str, name_value: str, description_value: str) -> str:
    """Drive the browser via an OpenAI function-calling loop."""
    client = OpenAI()
    model = os.getenv("OPENAI_MODEL", "gpt-4o")

    user_msg = (
        f"{goal}\n\n"
        f"Fill the Name field with: {name_value!r}\n"
        f"Fill the Description field with: {description_value!r}"
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]

    for step in range(25):
        logger.info("Agent step %d", step + 1)
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=OPENAI_TOOL_SCHEMAS,
            tool_choice="auto",
        )
        msg = resp.choices[0].message
        messages.append(msg.model_dump(exclude_none=True))

        if not msg.tool_calls:
            logger.info("Agent produced terminal message: %s", msg.content)
            return msg.content or "done"

        for call in msg.tool_calls:
            name = call.function.name
            try:
                args = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}

            if name == "finish":
                logger.info("Agent finished: %s", args.get("summary"))
                return args.get("summary", "done")

            fn = TOOL_REGISTRY.get(name)
            if not fn:
                result = f"Unknown tool: {name}"
            else:
                try:
                    result = fn(**args)
                except Exception as exc:
                    logger.exception("Tool %s raised", name)
                    result = f"ERROR: {exc}"

            # Screenshots are returned as dict — strip the base64 payload
            # from the textual tool result and re-attach it as a vision
            # message so the LLM can see the page.
            if isinstance(result, dict) and "base64" in result:
                b64 = result.pop("base64")
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": json.dumps(result),
                    }
                )
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Here is the current screenshot.",
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{b64}"
                                },
                            },
                        ],
                    }
                )
            else:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": json.dumps(result)
                        if not isinstance(result, str)
                        else result,
                    }
                )

    return "Reached step limit without finishing."


def run_scripted(url: str, name_value: str, description_value: str) -> str:
    """Deterministic fallback that exercises every required tool.

    Used when no OPENAI_API_KEY is set, or as a reliability backstop.
    """
    logger.info("Running scripted plan (no LLM).")

    tools.open_browser(headless=os.getenv("HEADLESS", "false").lower() == "true")
    tools.navigate_to_url(url)
    tools.take_screenshot("01_loaded.png")

    # The form on this page lives below the fold — scroll to it.
    tools.scroll(direction="down", amount=800)
    tools.take_screenshot("02_scrolled.png")

    name_coords = tools.find_field_coordinates("Name") or tools.find_field_coordinates(
        "username"
    )
    if not name_coords:
        raise RuntimeError("Could not locate the Name field.")
    logger.info("Name field at %s", name_coords)
    tools.click_on_screen(name_coords["x"], name_coords["y"])
    tools.send_keys(name_value)
    tools.take_screenshot("03_name_filled.png")

    desc_coords = tools.find_field_coordinates(
        "Description"
    ) or tools.find_field_coordinates("bio")
    if not desc_coords:
        # Scroll a bit more — description may be lower on the page.
        tools.scroll(direction="down", amount=400)
        desc_coords = tools.find_field_coordinates(
            "Description"
        ) or tools.find_field_coordinates("bio")
    if not desc_coords:
        raise RuntimeError("Could not locate the Description field.")
    logger.info("Description field at %s", desc_coords)
    # Double-click to select any prefilled text first, then type.
    tools.double_click(desc_coords["x"], desc_coords["y"])
    tools.send_keys(description_value)
    tools.take_screenshot("04_description_filled.png")

    return "Scripted run completed: Name and Description filled."
