"""Server-side AI configuration shared by the timeline and chat."""
import os

import httpx


def key_for(*names):
    for name in names:
        key = os.getenv(name, "").strip()
        if key and key.isascii() and key.isprintable() and " " not in key:
            return key
    return None


def gemini_key():
    return key_for("GOOGLE_API_KEY", "GEMINI_API_KEY")


def failure_reason(error):
    """Return a public reason without leaking request details or credentials."""
    code = getattr(getattr(error, "response", None), "status_code", None)
    code = code or getattr(error, "code", None)
    if code in (401, 403):
        return "authentication"
    if code == 429:
        return "rate_limit"
    if isinstance(error, (TimeoutError, httpx.TimeoutException)) or code in (408, 504):
        return "timeout"
    if isinstance(error, (OSError, httpx.TransportError)):
        return "network"
    if isinstance(error, ImportError):
        return "missing_sdk"
    if isinstance(error, (ValueError, KeyError, TypeError, IndexError)):
        return "invalid_response"
    return "provider_error"


def provider():
    if key_for("GROQ_API_KEY"):
        return "Groq"
    if gemini_key():
        return "Gemini"
    return None


def groq_text(messages, *, structured=False):
    payload = {
        "model": os.getenv("GROQ_MODEL") or "llama-3.3-70b-versatile",
        "messages": messages,
        "max_completion_tokens": 2048 if structured else 1024,
        "temperature": 0.1,
    }
    if structured:
        payload["response_format"] = {"type": "json_object"}
    response = httpx.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"].strip()},
        json=payload, timeout=30,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]
