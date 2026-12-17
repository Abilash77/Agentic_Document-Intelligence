from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

from pinecone import Pinecone
from backend.app.provider_utils import (
    OpenAI,
    check_ollama_health,
    get_embedding_dimension,
    get_embedding_provider,
    get_llm_provider,
)

PLACEHOLDER_PATTERNS = {
    "mock-key",
    "mock-index",
    "mock",
    "your-api-key",
    "your_openai_api_key",
    "your_pinecone_api_key",
    "your_pinecone_index_name",
    "your_aws_access_key_id",
    "your_aws_secret_access_key",
    "xxx",
    "placeholder",
    "test-key",
    "none",
    "null",
}


class ServiceConfigurationError(RuntimeError):
    """Raised when environment variables or service configurations are missing or placeholders."""


class ServiceConnectivityError(RuntimeError):
    """Raised when an external service cannot be reached or rejects authentication."""


def is_placeholder(val: Optional[str]) -> bool:
    if not val:
        return True
    cleaned = val.strip().lower()
    return cleaned in PLACEHOLDER_PATTERNS or cleaned.startswith("your_") or cleaned.startswith("mock-")


def validate_environment_variables() -> Dict[str, str]:
    """
    Validates presence of required environment variables according to configured providers:
    - LLM: 'ollama', 'openai', or 'groq'
    - Embeddings: 'ollama' or 'openai'
    - Vector Store: 'pinecone' or 'chroma'
    """
    llm_provider = get_llm_provider()
    emb_provider = get_embedding_provider()
    vector_store = os.getenv("VECTOR_STORE", "chroma").lower().strip()

    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    pinecone_key = os.getenv("PINECONE_API_KEY", "").strip()
    index_name = os.getenv("PINECONE_INDEX_NAME", "agentic-document-intelligence").strip()

    errors: List[str] = []

    if llm_provider == "openai" or emb_provider == "openai":
        if not openai_key or is_placeholder(openai_key):
            errors.append(
                "OPENAI_API_KEY is missing or placeholder while LLM_PROVIDER or EMBEDDING_PROVIDER is 'openai'. "
                "Set OPENAI_API_KEY in .env or switch to LLM_PROVIDER=ollama."
            )

    if vector_store == "pinecone":
        if not pinecone_key or is_placeholder(pinecone_key):
            errors.append(
                "PINECONE_API_KEY is missing or placeholder while VECTOR_STORE is 'pinecone'. "
                "Set PINECONE_API_KEY in .env or switch to VECTOR_STORE=chroma for local vector storage."
            )
        if not index_name or is_placeholder(index_name):
            errors.append(
                "PINECONE_INDEX_NAME is missing or placeholder while VECTOR_STORE is 'pinecone'. "
                "Set PINECONE_INDEX_NAME in .env or switch to VECTOR_STORE=chroma."
            )

    if errors:
        raise ServiceConfigurationError("\n".join(errors))

    return {
        "LLM_PROVIDER": llm_provider,
        "EMBEDDING_PROVIDER": emb_provider,
        "VECTOR_STORE": vector_store,
        "OPENAI_API_KEY": openai_key,
        "PINECONE_API_KEY": pinecone_key,
        "PINECONE_INDEX_NAME": index_name,
    }


def _sanitize_error_text(msg: str) -> str:
    return re.sub(
        r"\b(?:sk-[A-Za-z0-9_*-]{8,}|pcsk_[A-Za-z0-9_*-]{8,}|AKIA[0-9A-Z*]{8,}|AIza[0-9A-Za-z_*-]{8,})\b",
        "[REDACTED_KEY]",
        msg,
    )


def validate_openai_connectivity(api_key: str) -> None:
    """Validates that the OpenAI API key is active and authenticates with OpenAI."""
    try:
        from openai import OpenAI as DirectOpenAI
        client = DirectOpenAI(api_key=api_key)
        client.models.list()
    except Exception as exc:
        raise ServiceConnectivityError(
            f"Failed to authenticate with OpenAI API: {_sanitize_error_text(str(exc))}. Please verify your OPENAI_API_KEY in .env."
        ) from exc


def validate_ollama_connectivity() -> Dict[str, Any]:
    """Validates that local Ollama instance is running and reachable."""
    status = check_ollama_health()
    if not status["running"]:
        raise ServiceConnectivityError(
            f"Ollama is not responding at {status['url']}. "
            f"Please verify Ollama is installed and running (`ollama serve`). Error: {status.get('error')}"
        )
    return status


def validate_pinecone_connectivity_and_index(api_key: str, index_name: str) -> None:
    """Validates that Pinecone authenticates and the target index exists with matching dimension."""
    try:
        pc = Pinecone(api_key=api_key)
        indexes_info = pc.list_indexes()
        index_names = [idx.name for idx in indexes_info]
    except Exception as exc:
        raise ServiceConnectivityError(
            f"Failed to connect to Pinecone API: {_sanitize_error_text(str(exc))}. Please verify your PINECONE_API_KEY in .env."
        ) from exc

    expected_dim = get_embedding_dimension()
    if index_name not in index_names:
        raise ServiceConfigurationError(
            f"Configured Pinecone index '{index_name}' does not exist in your Pinecone project. "
            f"Available indexes: {index_names or 'none'}. "
            f"Please create an index with dimension {expected_dim} (metric: cosine) or switch to VECTOR_STORE=chroma."
        )

    index_description = pc.describe_index(index_name)
    dimension = getattr(index_description, "dimension", None)
    if dimension is not None and dimension != expected_dim:
        raise ServiceConfigurationError(
            f"Pinecone index '{index_name}' has dimension {dimension}, "
            f"but active embedding model requires dimension {expected_dim}."
        )


def validate_chroma_connectivity(collection_name: str = "agentic-document-intelligence") -> None:
    """Validates local ChromaDB persistence and collection initialization."""
    try:
        from backend.app.vector_store import ChromaVectorStore
        store = ChromaVectorStore(collection_name=collection_name)
        store.collection.count()
    except Exception as exc:
        raise ServiceConnectivityError(f"Failed to initialize local ChromaDB: {exc}") from exc


def perform_full_service_preflight(strict: bool = True) -> Dict[str, Any]:
    """
    Runs verification against configured LLM_PROVIDER, EMBEDDING_PROVIDER, and VECTOR_STORE.
    """
    llm_provider = get_llm_provider()
    vector_store = os.getenv("VECTOR_STORE", "chroma").lower().strip()

    report: Dict[str, Any] = {
        "valid": False,
        "llm": {"provider": llm_provider, "status": "untested"},
        "vector_store": {"provider": vector_store, "status": "untested"},
        "openai": {"status": "untested"},
        "pinecone": {"status": "untested"},
        "graph_db": {"status": "untested"},
        "sql_db": {"status": "untested"},
        "errors": [],
    }

    try:
        configs = validate_environment_variables()
    except ServiceConfigurationError as exc:
        report["errors"].append(str(exc))
        report["llm"]["status"] = "invalid_credentials"
        report["openai"]["status"] = "invalid_credentials"
        report["vector_store"]["status"] = "invalid_credentials"
        report["pinecone"]["status"] = "invalid_credentials"
        if strict:
            raise
        return report

    if llm_provider == "ollama":
        try:
            ollama_status = validate_ollama_connectivity()
            report["llm"]["status"] = "connected"
            report["llm"]["models"] = ollama_status.get("models", [])
            report["openai"]["status"] = "connected (via Ollama)"
        except Exception as exc:
            report["llm"]["status"] = "error"
            report["llm"]["detail"] = str(exc)
            report["openai"]["status"] = "error"
            report["errors"].append(str(exc))
            if strict:
                raise
    else:
        try:
            validate_openai_connectivity(configs["OPENAI_API_KEY"])
            report["llm"]["status"] = "connected"
            report["openai"]["status"] = "connected"
        except Exception as exc:
            report["llm"]["status"] = "error"
            report["llm"]["detail"] = str(exc)
            report["openai"]["status"] = "error"
            report["errors"].append(str(exc))
            if strict:
                raise

    if vector_store == "chroma":
        try:
            validate_chroma_connectivity(configs["PINECONE_INDEX_NAME"])
            report["vector_store"]["status"] = "connected"
            report["pinecone"]["status"] = "connected (via ChromaDB)"
        except Exception as exc:
            report["vector_store"]["status"] = "error"
            report["vector_store"]["detail"] = str(exc)
            report["pinecone"]["status"] = "error"
            report["errors"].append(str(exc))
            if strict:
                raise
    else:
        try:
            validate_pinecone_connectivity_and_index(configs["PINECONE_API_KEY"], configs["PINECONE_INDEX_NAME"])
            report["vector_store"]["status"] = "connected"
            report["vector_store"]["index_name"] = configs["PINECONE_INDEX_NAME"]
            report["pinecone"]["status"] = "connected"
        except Exception as exc:
            report["vector_store"]["status"] = "error"
            report["vector_store"]["detail"] = str(exc)
            report["pinecone"]["status"] = "error"
            report["errors"].append(str(exc))
            if strict:
                raise

    report["valid"] = len(report["errors"]) == 0
    return report
