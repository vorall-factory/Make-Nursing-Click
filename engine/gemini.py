"""Gemini (free tier) JSON helper: up to 3 keys, model fallbacks and retries.

KEYS (GitHub secrets): GEMINI_API_KEY, GEMINI_API_KEY_2, GEMINI_API_KEY_3 - the 2nd and 3rd are backups and optional.
Google counts the free limit per PROJECT, so each key must come from its own Google project to add real room.

OWNER RULE - once a key is used up, the bot uses the other ones:
  the best model on key 1, then key 2, then key 3; only when every key is used up for it does the next model get tried.
  A used-up key (429) is skipped right away - no waiting. If every key is busy, one 1-minute wait (a per-minute limit
  clears), then the next model.
"""
from __future__ import annotations

import json
import os
import time

import requests

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
KEY_SECRETS = ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3")
MODELS = ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-pro-latest"]
USED_UP = "429"


def keys() -> list[str]:
    """The keys that are set, in order, without duplicates."""
    return list(dict.fromkeys(k for k in (os.environ.get(s, "").strip() for s in KEY_SECRETS) if k))


def ask(prompt: str, model: str = "gemini-flash-latest", temperature: float = 1.0) -> dict | None:
    all_keys = keys()
    if not all_keys:
        return None
    errors = []
    for m in dict.fromkeys([model] + MODELS):
        for round_no in (1, 2):
            reasons = []
            for n, key in enumerate(all_keys, 1):
                answer, reason = _try(m, key, prompt, temperature)
                if answer is not None:
                    print(f"[gemini] {m} (key {n}): answered", flush=True)
                    return answer
                reasons.append(reason)
                errors.append(f"{m} (key {n}): {_hide(reason, all_keys)}")
            if round_no == 2 or any(r != USED_UP for r in reasons):
                break
            print(f"[gemini] {m}: every key is busy - waiting a minute before the next model", flush=True)
            time.sleep(60)
    print("[gemini] failed:", " | ".join(errors))
    return None


def _try(model: str, key: str, prompt: str, temperature: float) -> tuple[dict | None, str]:
    """One model on one key: (answer, "") or (None, reason). Google-busy errors and timeouts are retried here."""
    reason = ""
    for attempt in range(3):
        try:
            r = requests.post(URL.format(model=model), params={"key": key}, timeout=300, json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": temperature,
                                     "maxOutputTokens": 32768},
            })
            if r.status_code in (404, 429):                # model missing / this key used up: move on
                return None, str(r.status_code)
            if r.status_code in (500, 502, 503, 504):
                reason = str(r.status_code)
                time.sleep(20 * (attempt + 1))
                continue
            r.raise_for_status()
            return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"]), ""
        except requests.exceptions.HTTPError as e:         # bad or blocked key (400/403): next key
            return None, str(e)[:160]
        except requests.exceptions.RequestException as e:   # timeout / dropped connection
            reason = str(e)[:160]
            time.sleep(30 * (attempt + 1))
        except Exception as e:                             # truncated/invalid JSON: ask again; anything else: move on
            reason = str(e)[:160]
            if "JSON" not in reason and "Expecting" not in reason:
                return None, reason
            print(f"[gemini] {model}: unreadable answer, asking again", flush=True)
    return None, reason


def _hide(text: str, all_keys: list[str]) -> str:
    for k in all_keys:
        text = text.replace(k, "***")
    return text
