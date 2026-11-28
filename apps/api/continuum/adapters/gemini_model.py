"""Optional Gemini topic classifier, using only explicitly opted-in question text."""

import json
import re
import ssl
import threading
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

import certifi

from continuum.adapters.local_model import NoRedirect
from continuum.application.sessions import RateLimited, SlidingLimiter
from continuum.domain.query import TOPIC_ALIASES

DEFAULT_MODEL = "gemini-3.5-flash-lite"


class GeminiIntentModel:
    def __init__(self, api_key: str, model: str = DEFAULT_MODEL):
        if not api_key.strip() or not re.fullmatch(r"gemini-[a-zA-Z0-9.-]{1,80}", model):
            raise ValueError("Invalid Gemini configuration")
        self._api_key = api_key
        self.model = model
        self.slots = threading.BoundedSemaphore(1)
        # A conservative process-local cap; the provider's quota remains authoritative.
        self.limit = SlidingLimiter(30, 86400)

    def topic(self, question: str) -> str | None:
        if not self.slots.acquire(blocking=False):
            return None
        try:
            self.limit.check("gemini")
            allowed = [*TOPIC_ALIASES, "unknown"]
            payload = {
                "systemInstruction": {
                    "parts": [
                        {
                            "text": "Classify the user question into one reviewed decision topic. "
                            "Choose unknown for unrelated or ambiguous questions. "
                            "Never answer the question."
                        }
                    ]
                },
                "contents": [{"role": "user", "parts": [{"text": question}]}],
                "generationConfig": {
                    "temperature": 0,
                    "maxOutputTokens": 512,
                    "responseMimeType": "application/json",
                    "responseJsonSchema": {
                        "type": "object",
                        "properties": {"topic": {"type": "string", "enum": allowed}},
                        "required": ["topic"],
                        "additionalProperties": False,
                    },
                },
            }
            request = Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                json.dumps(payload).encode(),
                {"Content-Type": "application/json", "x-goog-api-key": self._api_key},
            )
            context = ssl.create_default_context(cafile=certifi.where())
            with build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect()).open(
                request, timeout=12
            ) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                return None
            candidate = json.loads(raw)["candidates"][0]
            if candidate.get("finishReason") != "STOP":
                return None
            parts = candidate["content"]["parts"]
            value = json.loads(
                "".join(part.get("text", "") for part in parts if not part.get("thought"))
            )
            if (
                isinstance(value, dict)
                and set(value) == {"topic"}
                and isinstance(value["topic"], str)
                and value["topic"] in TOPIC_ALIASES
            ):
                return str(value["topic"])
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RateLimited):
            return None
        finally:
            self.slots.release()
        return None
