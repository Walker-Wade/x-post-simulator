"""One chat-completions call to api.x.ai.

The request omits tools, search, and response-side agents. Web search and X
search are server tools that run only when the request asks for them. This
adapter never asks. Redirects are refused. The only URL is the chat
completions endpoint.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from x_post_simulator import DEFAULT_MODEL, XAI_CHAT_URL
from x_post_simulator.errors import UserError
from x_post_simulator.prompt import SYSTEM_PROMPT, user_prompt

XAI_API = "xai_api"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        raise UserError(f"Refusing redirect from the xAI endpoint to {newurl}.", code=4)


def build_body(draft: str, model: str, max_tokens: int) -> dict[str, Any]:
    if max_tokens < 1:
        raise UserError("max_tokens must be positive.")
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT.strip()},
            {"role": "user", "content": user_prompt(draft)},
        ],
        "max_tokens": max_tokens,
        "stream": False,
    }


def build_headers(api_key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "x-post-simulator/0.1",
    }


def transport(url: str, headers: dict[str, str], body: dict[str, Any], timeout: int) -> dict[str, Any]:
    if url != XAI_CHAT_URL:
        raise UserError(f"Refusing URL {url}. The only live endpoint is {XAI_CHAT_URL}.")
    payload = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise UserError(f"xAI returned HTTP {exc.code}: {detail[:500]}") from exc
    except urllib.error.URLError as exc:
        raise UserError(f"xAI request failed: {exc.reason}") from exc
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UserError("xAI response was not JSON.") from exc
    if not isinstance(parsed, dict):
        raise UserError("xAI response was not a JSON object.")
    parsed["_http_status"] = status
    return parsed


def message_text(payload: dict[str, Any]) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise UserError("xAI response did not include a message.") from exc
    if not isinstance(content, str) or not content.strip():
        raise UserError("xAI message content was empty.")
    return content


def usage_tokens(payload: dict[str, Any]) -> tuple[int, int] | None:
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return None
    prompt = usage.get("prompt_tokens", usage.get("input_tokens"))
    completion = usage.get("completion_tokens", usage.get("output_tokens"))
    if not isinstance(prompt, int) or not isinstance(completion, int):
        return None
    return prompt, completion


def default_model() -> str:
    import os

    return os.environ.get("XPOST_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL
