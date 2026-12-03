from __future__ import annotations

import json
import os
import re
import time

import requests

from core.prompts import (
    NOVEL_SYSTEM_PROMPT,
    CREATE_NOVEL_PROMPT,
    CHAPTER_PLAN_PROMPT,
    CONTINUE_NOVEL_PROMPT,
    MEMORY_COMPRESSION_PROMPT,
    CHARACTER_EXTRACTION_PROMPT,
    LORE_EXTRACTION_PROMPT,
    QA_PROMPT,
)

# Gnani Evon v3.5, served by the Gnani (Vachana) chat-completions API.
# Docs: https://docs.gnani.ai/api/LLM/chat-completions
STORY_MODEL = os.environ.get("GNANI_MODEL", "evon-v3.5")
API_URL = os.environ.get(
    "GNANI_API_URL", "https://api.vachana.ai/v1/chat/completions"
)

REQUEST_TIMEOUT = 300  # seconds; replies are not streamed
MAX_ATTEMPTS = 5
DEFAULT_MAX_TOKENS = 8192


class GnaniError(RuntimeError):
    """Raised for any failure talking to the Gnani API (shown in the UI)."""


def _api_key() -> str:
    key = os.environ.get("GNANI_API_KEY", "vach_1ytE2CY5X2F9LNyysybesC8mbcra5yQgRSoQSi3O7mlYlqQQw93dgHf6NXID1X5WXoexYODIMzbCePSF2HUe7loW9ivra9V2_3fca2bef3b512a42e86991e0b3591842").strip()
    if not key:
        raise GnaniError(
            "GNANI_API_KEY is not set. Get an Evon v3.5 API key from Gnani "
            "(https://docs.gnani.ai/api/LLM/quickstart) and set it in your "
            "environment before launching  "
        )
    return key


def _error_detail(resp: requests.Response) -> str:
    try:
        body = resp.json()
        err = body.get("error", body) if isinstance(body, dict) else body
        if isinstance(err, dict):
            code = err.get("code") or err.get("type") or ""
            msg = err.get("message") or ""
            return f"{code}: {msg}".strip(": ")
        return str(err)
    except ValueError:
        return resp.text[:300]


def _retry_after(resp: requests.Response, default: float) -> float:
    try:
        return min(float(resp.headers.get("Retry-After", default)), 60.0)
    except ValueError:
        return default


_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def llm(
    prompt: str,
    system: str = NOVEL_SYSTEM_PROMPT,
    temperature: float = 0.8,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    thinking: bool = False,
) -> str:
    """One chat completion against Evon v3.5.

    Thinking is off by default: it counts against the output limit and the
    daily token quota, and none of the prompts here need it.
    """
    payload: dict = {
        "model": STORY_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if not thinking:
        payload["reasoning_effort"] = "none"
    headers = {"X-API-Key-ID": _api_key()}

    last_error = "unknown error"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            resp = requests.post(
                API_URL, headers=headers, json=payload, timeout=REQUEST_TIMEOUT
            )
        except (requests.ConnectionError, requests.Timeout) as exc:
            last_error = f"network error: {exc}"
            time.sleep(min(2**attempt, 20))
            continue

        if resp.status_code == 200:
            choice = resp.json()["choices"][0]
            content = _THINK_RE.sub("", choice["message"].get("content") or "").strip()
            if not content:
                raise GnaniError(
                    "Evon returned an empty reply "
                    f"(finish_reason={choice.get('finish_reason')})."
                )
            return content

        detail = _error_detail(resp)
        if resp.status_code == 429:
            # Free tier allows one request at a time. Back off and retry,
            # but a spent daily quota will not clear until midnight IST.
            if "quota" in detail.lower() or "limit_exceeded" in detail.lower():
                raise GnaniError(f"Gnani daily limit reached ({detail}).")
            last_error = f"rate limited ({detail})"
            time.sleep(_retry_after(resp, default=2.0 * attempt))
            continue
        if resp.status_code >= 500:
            last_error = f"server error {resp.status_code} ({detail})"
            time.sleep(min(2**attempt, 20))
            continue
        # 400 / 401 / 403 etc. will not succeed on retry.
        raise GnaniError(f"Gnani API error {resp.status_code}: {detail}")

    raise GnaniError(f"Gnani API failed after {MAX_ATTEMPTS} attempts: {last_error}")


def classify_intent(user_input: str) -> str:
    text = user_input.lower().strip()
    new_keywords = [
        "new novel",
        "new story",
        "write a novel",
        "create a novel",
        "start a novel",
        "novel idea",
    ]
    question_keywords = ["who", "what", "when", "where", "why", "how"]
    if any(k in text for k in new_keywords):
        return "NEW_NOVEL"
    if "?" in text:
        return "QUESTION"
    if any(text.startswith(k) for k in question_keywords):
        return "QUESTION"
    return "CONTINUE"


def create_first_chapter(idea: str) -> str:
    return llm(CREATE_NOVEL_PROMPT.format(idea=idea))


def create_chapter_plan(memory: str, instruction: str) -> str:
    return llm(
        CHAPTER_PLAN_PROMPT.format(memory=memory, instruction=instruction),
        temperature=0.4,
    )


def generate_chapter(memory: str, plan: str, instruction: str) -> str:
    return llm(
        CONTINUE_NOVEL_PROMPT.format(memory=memory, plan=plan, instruction=instruction)
    )


def compress_memory(chapter: str) -> str:
    return llm(
        MEMORY_COMPRESSION_PROMPT.format(chapter=chapter),
        temperature=0.2,
    )


def extract_characters(chapter: str) -> list[dict]:
    result = llm(
        CHARACTER_EXTRACTION_PROMPT.format(chapter=chapter),
        temperature=0.1,
        max_tokens=2048,
    )
    # The model may wrap the JSON in a markdown fence or add a sentence.
    start, end = result.find("["), result.rfind("]")
    if start == -1 or end <= start:
        return []
    try:
        data = json.loads(result[start : end + 1])
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def extract_lore(chapter: str) -> str:
    return llm(
        LORE_EXTRACTION_PROMPT.format(chapter=chapter),
        temperature=0.2,
    )


def answer_story_question(context: str, question: str) -> str:
    return llm(
        QA_PROMPT.format(context=context, question=question),
        temperature=0.1,
    )


def generate_story_package(memory: str, instruction: str) -> dict:
    plan = create_chapter_plan(memory, instruction)
    chapter = generate_chapter(memory, plan, instruction)
    summary = compress_memory(chapter)
    characters = extract_characters(chapter)
    lore = extract_lore(chapter)
    return {
        "plan": plan,
        "chapter": chapter,
        "summary": summary,
        "characters": characters,
        "lore": lore,
    }
