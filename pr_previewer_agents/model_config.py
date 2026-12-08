"""The single free-tier Gemini model shared by all three reviewers."""

import os
from pathlib import Path

from dotenv import load_dotenv
from google.adk.models import Gemini
from google.genai import types

# Same file `adk web` reads. Real environment variables always win over it.
ENV_FILE = Path(__file__).with_name(".env")

# Transient server errors and timeouts get one retry (2 attempts in total).
# 429 is deliberately absent: free-quota exhaustion is reported, never retried.
RETRY_OPTIONS = types.HttpRetryOptions(
    attempts=2,
    initial_delay=2.0,
    max_delay=5.0,
    http_status_codes=[408, 500, 502, 503, 504],
)


def llm_model_id() -> str:
    """Return the pinned model ID from LLM_MODEL, or fail loudly.

    An empty model would make ADK silently use its own built-in default model,
    which is a fallback this project must never take.
    """
    load_dotenv(ENV_FILE, override=False)
    model = os.getenv("LLM_MODEL", "").strip()
    if not model:
        raise RuntimeError(
            f"LLM_MODEL is not set. Put an explicit free Gemini model ID in the "
            f"environment or in {ENV_FILE}."
        )
    if model.endswith("-latest"):
        raise RuntimeError(
            f"LLM_MODEL={model!r} is an alias. Pin an explicit model ID instead."
        )
    return model


def llm_model() -> Gemini:
    """The Gemini model for one reviewer, with the project's retry policy."""
    return Gemini(model=llm_model_id(), retry_options=RETRY_OPTIONS)
