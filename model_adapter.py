"""Select one evaluator-injected model. Never probe providers or fall back."""
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from openai import AsyncOpenAI

# Intersection of the Kaggle sponsored table and Google's kit at review time.
APPROVED = frozenset("""
gemini-4-carbon gemini-4-neon gemini-4-hydrogen gemini-4-argon
gemini-3.8-flash gemini-3.1-pro-preview gemma-4-26b claude-opus-5-5
gpt-oss-120b glm-5.2 llama-4-maverick
""".split())
DEFAULT = "gemini-3.8-flash"


@dataclass(frozen=True)
class ModelAdapter:
    name: str
    endpoint: str = field(repr=False)
    key: str = field(repr=False)

    @classmethod
    def from_env(cls, env):
        mode = env.get("RIVET_MODE", "official")
        name = env["MODEL_NAME"]
        api = env["MODEL_API"]
        if mode == "official":
            if (name not in APPROVED or name != env.get("RIVET_TARGET", DEFAULT)
                    or api != "google-cloud/" + name):
                raise ValueError("Declared sponsored target and injected model must agree")
        elif mode == "development":
            if not name or api != "openai-compatible/" + name:
                raise ValueError("Expected a separate development entry")
        else:
            raise ValueError("Unknown model mode")
        endpoint = env["MODEL_BASE_URL"]
        url = urlsplit(endpoint)
        key = env["MODEL_API_KEY"]
        if (not key.strip() or not url.hostname or url.scheme not in ("http", "https")
                or url.username is not None or url.query or url.fragment):
            raise ValueError("Missing or invalid evaluator connection")
        if mode == "official" and (url.hostname == "groq.com" or url.hostname.endswith(".groq.com")):
            raise ValueError("Development provider forbidden in official mode")
        return cls(name, endpoint, key)

    def connect(self):
        return AsyncOpenAI(base_url=self.endpoint, api_key=self.key, timeout=1750, max_retries=0)
