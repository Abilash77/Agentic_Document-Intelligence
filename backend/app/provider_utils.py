from __future__ import annotations

import json
import os
import urllib.request
from typing import Any, Dict, Optional
from dotenv import load_dotenv
from openai import OpenAI as RealOpenAI

load_dotenv()


def get_llm_provider() -> str:
    return os.getenv("LLM_PROVIDER", "openai").lower().strip()


def get_embedding_provider() -> str:
    return os.getenv("EMBEDDING_PROVIDER", os.getenv("LLM_PROVIDER", "openai")).lower().strip()


def get_ollama_base_url() -> str:
    url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
    return url.rstrip("/")


def check_ollama_health(base_url: Optional[str] = None) -> Dict[str, Any]:
    url = (base_url or get_ollama_base_url()).rstrip("/")
    try:
        req = urllib.request.Request(f"{url}/api/tags", headers={"User-Agent": "ADI-Ollama-Client"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name", "") for m in data.get("models", [])]
                return {"running": True, "models": models, "url": url}
    except Exception as exc:
        return {"running": False, "models": [], "url": url, "error": str(exc)}
    return {"running": False, "models": [], "url": url, "error": "Unknown status"}


def get_embedding_dimension(model_name: Optional[str] = None) -> int:
    model = (model_name or os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")).lower().strip()
    if "nomic" in model:
        return 768
    if "mxbai" in model:
        return 1024
    if "bge-m3" in model:
        return 1024
    if "all-minilm" in model:
        return 384
    if "text-embedding-3-large" in model:
        return 3072
    return 1536


def resolve_model_name(model: str) -> str:
    """
    Maps abstract model tier names to concrete models for the active LLM_PROVIDER.
    """
    llm_provider = get_llm_provider()
    if llm_provider == "ollama":
        return os.getenv("OLLAMA_CHAT_MODEL", "llama3.2").strip()

    env_model = os.getenv("OPENAI_MODEL", "").strip()
    if env_model:
        return env_model

    pipeline_model = os.getenv("OPENAI_PIPELINE_MODEL", "gpt-4o-mini").strip()
    answer_model = os.getenv("OPENAI_ANSWER_MODEL", "gpt-4o").strip()

    cleaned = model.strip().lower()
    if cleaned in ("gpt-5.1", "gpt-5", "gpt-5-large", "gpt-4o"):
        return answer_model
    if "mini" in cleaned or "small" in cleaned or "flash" in cleaned or "gpt-5" in cleaned:
        return pipeline_model

    return model


def resolve_embedding_model_name(model: str) -> str:
    emb_provider = get_embedding_provider()
    if emb_provider == "ollama":
        return os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text").strip()
    return model


class _SafeCompletionsWrapper:
    def __init__(self, real_completions: Any, provider: str, base_url: str):
        self._real_completions = real_completions
        self._provider = provider
        self._base_url = base_url

    def create(self, *args: Any, **kwargs: Any) -> Any:
        if "model" in kwargs:
            kwargs["model"] = resolve_model_name(kwargs["model"])
        try:
            return self._real_completions.create(*args, **kwargs)
        except Exception as exc:
            err_msg = str(exc)
            if self._provider == "ollama" and (
                "Connection refused" in err_msg
                or "Failed to connect" in err_msg
                or "ConnectError" in type(exc).__name__
                or "APIConnectionError" in type(exc).__name__
            ):
                raise RuntimeError(
                    f"Could not connect to Ollama at '{self._base_url}'. "
                    f"Please ensure Ollama is installed and running (`ollama serve`). Details: {exc}"
                ) from exc
            if "model" in err_msg.lower() and "not found" in err_msg.lower():
                model = kwargs.get("model", "")
                raise RuntimeError(
                    f"Ollama model '{model}' not found. Please pull it first using 'ollama pull {model}'."
                ) from exc
            raise

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real_completions, name)


class _SafeChatWrapper:
    def __init__(self, real_chat: Any, provider: str, base_url: str):
        self._real_chat = real_chat
        self.completions = _SafeCompletionsWrapper(real_chat.completions, provider=provider, base_url=base_url)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real_chat, name)


class _SafeEmbeddingsWrapper:
    def __init__(self, real_embeddings: Any, provider: str, base_url: str):
        self._real_embeddings = real_embeddings
        self._provider = provider
        self._base_url = base_url

    def create(self, *args: Any, **kwargs: Any) -> Any:
        if "model" in kwargs:
            kwargs["model"] = resolve_embedding_model_name(kwargs["model"])
        try:
            return self._real_embeddings.create(*args, **kwargs)
        except Exception as exc:
            err_msg = str(exc)
            if self._provider == "ollama" and (
                "Connection refused" in err_msg
                or "Failed to connect" in err_msg
                or "ConnectError" in type(exc).__name__
                or "APIConnectionError" in type(exc).__name__
            ):
                raise RuntimeError(
                    f"Could not connect to Ollama at '{self._base_url}'. "
                    f"Please ensure Ollama is installed and running (`ollama serve`). Details: {exc}"
                ) from exc
            if "model" in err_msg.lower() and "not found" in err_msg.lower():
                model = kwargs.get("model", "")
                raise RuntimeError(
                    f"Ollama embedding model '{model}' not found. Please pull it first using 'ollama pull {model}'."
                ) from exc
            raise

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real_embeddings, name)


class OpenAI(RealOpenAI):
    def __new__(cls, api_key: Optional[str] = None, **kwargs: Any) -> RealOpenAI:
        provider = get_llm_provider()
        emb_provider = get_embedding_provider()
        base_url = get_ollama_base_url()

        if provider == "ollama" or emb_provider == "ollama":
            v1_url = f"{base_url}/v1"
            client = RealOpenAI(base_url=v1_url, api_key="ollama", **kwargs)
        elif provider == "groq":
            groq_api_key = os.getenv("GROQ_API_KEY", "").strip()
            if not groq_api_key or groq_api_key in ("mock-key", "your-api-key"):
                raise RuntimeError("GROQ_API_KEY must be set to a valid key when LLM_PROVIDER=groq")
            client = RealOpenAI(base_url="https://api.groq.com/openai/v1", api_key=groq_api_key, **kwargs)
        else:
            openai_key = api_key or os.getenv("OPENAI_API_KEY", "").strip()
            if not openai_key or openai_key in ("mock-key", "your-api-key", "your_openai_api_key"):
                raise RuntimeError("OPENAI_API_KEY must be set in .env with a valid API key (not 'mock-key')")
            client = RealOpenAI(api_key=openai_key, **kwargs)

        client.chat = _SafeChatWrapper(client.chat, provider=provider, base_url=base_url)
        client.embeddings = _SafeEmbeddingsWrapper(client.embeddings, provider=emb_provider, base_url=base_url)
        return client


def get_llm_client(*args: Any, **kwargs: Any) -> OpenAI:
    return OpenAI(*args, **kwargs)
