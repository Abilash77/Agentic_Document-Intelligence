import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from backend.app.credentials import perform_full_service_preflight
from backend.app.provider_utils import (
    get_embedding_dimension,
    get_embedding_provider,
    get_llm_provider,
    resolve_embedding_model_name,
    resolve_model_name,
)
from backend.app.vector_store import ChromaVectorStore, VectorQueryResult, get_configured_vector_store


class TestOllamaAndChromaProviders(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_chroma_store_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_provider_model_resolution(self):
        with patch.dict(os.environ, {
            "LLM_PROVIDER": "ollama",
            "OLLAMA_CHAT_MODEL": "llama3.2:3b",
            "EMBEDDING_PROVIDER": "ollama",
            "OLLAMA_EMBED_MODEL": "nomic-embed-text:latest",
        }):
            self.assertEqual(get_llm_provider(), "ollama")
            self.assertEqual(get_embedding_provider(), "ollama")
            self.assertEqual(resolve_model_name("gpt-4o"), "llama3.2:3b")
            self.assertEqual(resolve_model_name("gpt-5-mini"), "llama3.2:3b")
            self.assertEqual(resolve_embedding_model_name("text-embedding-3-small"), "nomic-embed-text:latest")
            self.assertEqual(get_embedding_dimension("nomic-embed-text"), 768)
            self.assertEqual(get_embedding_dimension("mxbai-embed-large"), 1024)
            self.assertEqual(get_embedding_dimension("text-embedding-3-small"), 1536)

    def test_chroma_vector_store_crud(self):
        store = ChromaVectorStore(
            collection_name="test_collection_adi",
            storage_path=self.temp_dir,
        )

        test_vectors = [
            {
                "id": "rec_001",
                "values": [0.1] * 768,
                "metadata": {
                    "source_chunk_id": "chunk_001",
                    "document_id": "doc_test",
                    "text": "First passage regarding cloud metrics.",
                    "page": 1,
                },
            },
            {
                "id": "rec_002",
                "values": [0.8] * 768,
                "metadata": {
                    "source_chunk_id": "chunk_002",
                    "document_id": "doc_test",
                    "text": "Second passage regarding datacenter costs.",
                    "page": 2,
                },
            },
        ]

        upserted = store.upsert(test_vectors, namespace="default")
        self.assertEqual(upserted, 2)

        query_res = store.query(vector=[0.1] * 768, top_k=2, namespace="default")
        self.assertIsInstance(query_res, VectorQueryResult)
        self.assertEqual(len(query_res.matches), 2)
        top_match = query_res.matches[0]
        self.assertEqual(top_match.id, "rec_001")
        self.assertGreater(top_match.score, 0.95)
        self.assertEqual(top_match.metadata["source_chunk_id"], "chunk_001")

        stats = store.describe_index_stats()
        self.assertEqual(stats["total_vector_count"], 2)

        store.delete(ids=["rec_001"], namespace="default")
        stats_after = store.describe_index_stats()
        self.assertEqual(stats_after["total_vector_count"], 1)

    def test_get_configured_vector_store_chroma(self):
        with patch.dict(os.environ, {"VECTOR_STORE": "chroma", "PINECONE_INDEX_NAME": "test_local_idx"}):
            store = get_configured_vector_store()
            self.assertIsInstance(store, ChromaVectorStore)

    def test_preflight_passes_with_ollama_and_chroma(self):
        with patch.dict(os.environ, {
            "LLM_PROVIDER": "ollama",
            "EMBEDDING_PROVIDER": "ollama",
            "VECTOR_STORE": "chroma",
        }):
            with patch("backend.app.credentials.validate_ollama_connectivity") as mock_ollama:
                mock_ollama.return_value = {"running": True, "models": ["llama3.2:latest", "nomic-embed-text:latest"]}
                report = perform_full_service_preflight(strict=False)
                self.assertTrue(report["valid"], f"Expected preflight valid, got errors: {report.get('errors')}")
                self.assertEqual(report["llm"]["provider"], "ollama")
                self.assertEqual(report["vector_store"]["provider"], "chroma")
                self.assertEqual(report["vector_store"]["status"], "connected")


if __name__ == "__main__":
    unittest.main()
