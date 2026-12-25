"""One function to call an LLM. Only this file knows which company is behind it."""
import re
import time

import anthropic
from google import genai
from google.genai import errors, types

import config

MODELS = {
    "gemini-3.5-flash-lite": {"label": "Gemini 3.5 Flash-Lite", "key": "GEMINI_API_KEY"},
    "claude-haiku-5-5": {"label": "Claude Haiku 5.5", "key": "ANTHROPIC_API_KEY"},
}
DEFAULT_MODEL = "gemini-3.5-flash-lite"
WAITS = [8, 20, 40]  # seconds to wait after a "too many requests" reply


class LLMError(Exception):
    """A problem with the LLM, in plain words."""


class _Busy(Exception):
    """The service asked us to slow down."""


def available() -> list[dict]:
    return [{"id": name, "label": m["label"], "ready": bool(config.get(m["key"]))} for name, m in MODELS.items()]


def first_ready() -> str | None:
    return next((m["id"] for m in available() if m["ready"]), None)


def call_llm(system: str, messages: list[dict], model: str = DEFAULT_MODEL, json_reply: bool = True,
             on_wait=lambda seconds: None) -> str:
    """Send the system prompt and the FULL message history, return the reply text.

    messages: [{"role": "user" or "assistant", "content": "..."}]. An LLM remembers nothing
    between calls, so every call carries everything that happened before.
    """
    if model not in MODELS:
        raise LLMError(f"Unknown model: {model}")
    if not config.get(MODELS[model]["key"]):
        raise LLMError(f"Add the key for {MODELS[model]['label']} on the Setup screen first.")
    ask = _claude if model.startswith("claude") else _gemini
    for wait in [*WAITS, None]:
        try:
            return ask(system, messages, model, json_reply)
        except _Busy as error:
            if wait is None:
                raise LLMError(f"{MODELS[model]['label']} is over its limit right now. Wait a few minutes, "
                               "or pick the other model.") from error
            on_wait(wait)
            time.sleep(wait)


def _gemini(system, messages, model, json_reply) -> str:
    client = genai.Client(api_key=config.get("GEMINI_API_KEY"), http_options=types.HttpOptions(timeout=120_000))
    contents = [types.Content(role="model" if m["role"] == "assistant" else "user",
                              parts=[types.Part.from_text(text=m["content"])]) for m in messages]
    settings = types.GenerateContentConfig(system_instruction=system,
                                           response_mime_type="application/json" if json_reply else "text/plain")
    try:
        reply = client.models.generate_content(model=model, contents=contents, config=settings)
    except errors.APIError as error:
        if error.code in (429, 500, 503):
            raise _Busy from error
        if error.code in (400, 401, 403) and "key" in str(error).lower():
            raise LLMError("Gemini refused the key. Check it on the Setup screen.") from error
        raise LLMError(f"Gemini returned an error (code {error.code}).") from error
    except Exception as error:
        raise LLMError("Could not reach Gemini. Check your internet connection.") from error
    if not reply.text:
        raise LLMError("Gemini returned an empty reply. Try asking again.")
    return reply.text


def _claude(system, messages, model, json_reply) -> str:
    # The prompt already asks for JSON, so json_reply needs no extra setting here.
    client = anthropic.Anthropic(api_key=config.get("ANTHROPIC_API_KEY"), timeout=120, max_retries=0)
    try:
        reply = client.messages.create(
            model=model, max_tokens=8000, system=system, messages=messages,
            thinking={"type": "adaptive"}, output_config={"effort": "medium"},
            cache_control={"type": "ephemeral"})  # repeated history costs less on later calls
    except (anthropic.RateLimitError, anthropic.InternalServerError) as error:
        raise _Busy from error
    except anthropic.AuthenticationError as error:
        raise LLMError("Claude refused the key. Check it on the Setup screen.") from error
    except anthropic.APIConnectionError as error:
        raise LLMError("Could not reach Claude. Check your internet connection.") from error
    except anthropic.APIStatusError as error:
        raise LLMError(f"Claude returned an error (code {error.status_code}).") from error
    text = "".join(block.text for block in reply.content if block.type == "text")
    if reply.stop_reason == "refusal" or not text:
        raise LLMError("Claude did not answer this one. Try rephrasing the question.")
    return text


def strip_fences(text: str) -> str:
    """Models sometimes wrap JSON in ``` fences."""
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
