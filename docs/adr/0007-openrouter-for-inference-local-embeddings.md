# ADR 7: OpenRouter for inference, local embeddings

Status: accepted (slice 1).

## Context

The brief asks for a unified model interface with one working provider. A reviewer must be able to run the stack with one key, or with none for everything except replies. Retrieval needs embeddings for about 20 short markdown documents per Org.

## Decision

**Chat inference goes through OpenRouter. Embeddings run locally with fastembed and `BAAI/bge-small-en-v1.5`.**

- **One key, many models.** OpenRouter speaks the OpenAI API and serves models from several vendors. The Catalog lists four (`harness/builtin.py`); [the model comparison](../model-comparison.md) picked `google/gemini-2.5-flash-lite` as the default for passing every check at the lowest latency, at $0.10 / $0.40 per million input / output tokens. Changing an Agent's model is a config change that goes through a Version.
- **One place knows the provider.** `core/inference.py` builds the PydanticAI model. The runtime, eval runner, summary job and Studio builder take a `model_factory` and never import the provider. Provider errors (429, 5xx, timeouts, connection errors) are retried twice with growing waits by the OpenAI client (`PROVIDER_RETRIES`), then the Turn fails with a fallback reply.
- **Without a key, nothing crashes.** `build_model` raises `InferenceNotConfigured`. A Turn records `inference_not_configured` and returns the fallback reply; every other page works.
- **Local embeddings.** fastembed runs the ONNX model on the CPU with no torch, so the image stays small and retrieval needs no key and no network once the model is in the image (`HF_HUB_OFFLINE=1`). The model is downloaded at image build time. Vectors are 384-dimensional, stored in pgvector with an HNSW cosine index.

We considered:

- **Calling one vendor's API directly.** It locks the Catalog to that vendor's models.
- **LiteLLM as a proxy.** See [ADR 1](0001-python-fastapi-pydanticai-not-langgraph.md).
- **Hosted embeddings.** They need a second key and a network call per search.
- **sentence-transformers.** It pulls in torch, about 2 GB more in the image.

## Consequences

- Only one provider is verified. Another OpenAI-compatible endpoint, such as vLLM or Ollama for self-hosted serving, needs a base URL on the Catalog's model entry and a branch in `build_model`; `openrouter_model` already takes `base_url`. Not built.
- Re-embedding is needed if the embedding model changes. `EMBEDDING_DIMENSIONS` is fixed in the schema.
- `bge-small` is enough for this knowledge base: `tests/integration/test_retrieval_quality.py` checks, with the real embedding model, that the expected document is in the top three results for nine questions.
