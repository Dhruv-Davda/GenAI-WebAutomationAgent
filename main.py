"""
Entry point for the website automation agent.

Usage:
    python main.py              # uses LLM if OPENAI_API_KEY is set, else scripted
    python main.py --scripted   # force the deterministic plan
    python main.py --llm        # force the LLM-driven loop
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from dotenv import load_dotenv

import agent
import tools


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def main() -> int:
    load_dotenv()
    configure_logging()

    parser = argparse.ArgumentParser(description="Website automation agent")
    parser.add_argument("--scripted", action="store_true", help="Force scripted mode")
    parser.add_argument("--llm", action="store_true", help="Force LLM mode")
    parser.add_argument("--url", default=os.getenv("TARGET_URL",
        "https://ui.shadcn.com/docs/forms/react-hook-form"))
    parser.add_argument("--name", default=os.getenv("FORM_NAME", "John Doe"))
    parser.add_argument(
        "--description",
        default=os.getenv(
            "FORM_DESCRIPTION",
            "An AI-powered automation agent built with Playwright.",
        ),
    )
    args = parser.parse_args()

    use_llm = args.llm or (not args.scripted and bool(os.getenv("OPENAI_API_KEY")))

    log = logging.getLogger("main")
    log.info("Target URL : %s", args.url)
    log.info("Name       : %s", args.name)
    log.info("Description: %s", args.description)
    log.info("Mode       : %s", "LLM" if use_llm else "scripted")

    try:
        if use_llm:
            goal = (
                f"Navigate to {args.url}. Locate the Name and Description form "
                "fields and fill them with the values provided. Verify by "
                "screenshot."
            )
            # Open the browser up-front so even the LLM doesn't need an extra
            # tool round-trip for the obvious first step.
            tools.open_browser(
                headless=os.getenv("HEADLESS", "false").lower() == "true"
            )
            summary = agent.run_with_llm(goal, args.name, args.description)
        else:
            summary = agent.run_scripted(args.url, args.name, args.description)

        log.info("RESULT: %s", summary)
        log.info("Screenshots in ./screenshots/")
        # Keep the browser open briefly so the user can see the result.
        input("Press Enter to close the browser...")
    except Exception:
        log.exception("Agent failed.")
        return 1
    finally:
        tools.close_browser()

    return 0


if __name__ == "__main__":
    sys.exit(main())
