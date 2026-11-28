"""Optional loopback Ollama intent adapter; no source bodies or credentials are sent."""

import json
import threading
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from continuum.domain.query import TOPIC_ALIASES


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


class LocalIntentModel:
    def __init__(self, model: str):
        if "cloud" in model.casefold() or len(model) > 100:
            raise ValueError("Use an installed local model, not a cloud model")
        self.model = model
        self.slots = threading.BoundedSemaphore(1)

    def topic(self, question: str) -> str | None:
        if not self.slots.acquire(blocking=False):
            return None
        try:
            payload = {
                "model": self.model,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0, "num_predict": 64},
                "messages": [
                    {
                        "role": "system",
                        "content": "Classify the user question into one of these decision topics: "
                        + ", ".join(TOPIC_ALIASES)
                        + '. Return only JSON {"topic": string or null}. '
                        "Use null for unrelated, ambiguous, or unsupported questions. "
                        "Do not answer the question.",
                    },
                    {"role": "user", "content": question},
                ],
            }
            request = Request(
                "http://127.0.0.1:11434/api/chat",
                json.dumps(payload).encode(),
                {"Content-Type": "application/json"},
            )
            with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=8) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                return None
            result = json.loads(json.loads(raw)["message"]["content"])
            if (
                isinstance(result, dict)
                and set(result) == {"topic"}
                and isinstance(result["topic"], str)
                and result["topic"] in TOPIC_ALIASES
            ):
                return str(result["topic"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None
        finally:
            self.slots.release()
        return None
