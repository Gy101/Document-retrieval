# Doc Format Agent Harness (Python)

Python **LangGraph** harness that wraps the existing Java document engine as tools. It adds:

- LLM-driven planning and tool selection (rule planner as fallback);
- LLM reflection over tool observations, with one checkpoint reflection by default;
- structural coverage guardrail so an LLM omission cannot skip local checks;
- human-in-the-loop approval;
- persistent run state, step trace, token budget and restart recovery;
- MCP tools and an optional pgvector retrieval index over template comments,
  YAML rules, paragraphs and page settings.

The Java/Vue application remains the document engine and UI; this service does not
re-implement DOCX parsing or format strategies.

## 1. Architecture

```text
Vue Agent Lab (5173)
        │ /agent-api
        ▼
FastAPI Harness (8090) ── LangGraph ── LLM Planner / Reflector
        │                         │
        │ X-Internal-Token        │ Memory or pgvector RAG
        ▼                         ▼
Java internal tools (8080)     template comments / rules / paragraphs
  parse / metadata / strategy / compare
        │
        └── OpenAI-compatible LLM (Pollinations / DeepSeek / Ark / Ollama)
```

The Java process must be running with the same `AGENT_INTERNAL_TOKEN` as Python
(`DOC_AGENT_JAVA_INTERNAL_TOKEN`). The internal endpoints are intentionally
excluded from the normal JWT interceptor and guarded by this shared token.

## 2. Requirements

- Python 3.13
- A running Java backend on `http://127.0.0.1:8080`
- Optional: PostgreSQL 16 + pgvector for persistent retrieval

## 3. Install

From this directory:

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install -r requirements.txt
```

If the repository path contains non-ASCII characters and `venv` fails on Windows,
install into a local target directory instead:

```powershell
python -m pip install --no-cache-dir --target .deps -r requirements.txt
$env:PYTHONPATH=".deps;.deps\win32;.deps\win32\lib"
```

## 4. Configure

Copy `.env.example` at the repository root, or create `agent-python/.env`:

```dotenv
DOC_AGENT_JAVA_BASE_URL=http://127.0.0.1:8080
DOC_AGENT_JAVA_INTERNAL_TOKEN=dev-internal-token
DOC_AGENT_VECTOR_STORE=memory
DOC_AGENT_APPROVAL_HIGH_THRESHOLD=10
DOC_AGENT_APPROVAL_MIDDLE_THRESHOLD=50

# Free default: Pollinations OpenAI-compatible endpoint, no API key.
DOC_AGENT_LLM_ENABLED=true
DOC_AGENT_LLM_PLANNER_ENABLED=true
DOC_AGENT_LLM_REFLECT_ENABLED=true
DOC_AGENT_LLM_PROVIDER=pollinations
DOC_AGENT_LLM_BASE_URL=https://text.pollinations.ai/openai
DOC_AGENT_LLM_MODEL=openai-fast
DOC_AGENT_LLM_API_KEY=
# Anonymous free tier: about one reply every 45 seconds per IP.
DOC_AGENT_LLM_MIN_INTERVAL_SECONDS=46
# false = one reflection after the plan/failure; true = reflect every step.
DOC_AGENT_LLM_REFLECT_EVERY_STEP=false
```

The public Pollinations endpoint is a demo convenience, not a production
privacy boundary. Switch `DOC_AGENT_LLM_BASE_URL`/`MODEL`/`API_KEY` to DeepSeek,
Ark or a local Ollama endpoint before sending real documents, and set
`DOC_AGENT_LLM_REFLECT_EVERY_STEP=true` when the provider has no tight rate
limit.

For pgvector:

```dotenv
DOC_AGENT_VECTOR_STORE=pgvector
DOC_AGENT_POSTGRES_DSN=postgresql://docagent:docagent123@127.0.0.1:5432/doc_agent
```

Apply `deploy/postgres/rag.sql` once before starting with pgvector.

## 5. Run

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8090
```

Health check:

```bash
curl http://127.0.0.1:8090/health
```

Open the frontend at `http://127.0.0.1:5173/agent-lab`.

### MCP server

```bash
# stdio (for Claude Desktop / MCP clients)
python -m app.mcp_server

# streamable HTTP
DOC_AGENT_MCP_TRANSPORT=streamable-http DOC_AGENT_MCP_PORT=8091 python -m app.mcp_server
```

MCP tools: `validate_document`, `get_run`, `approve_run`, `search_knowledge`.

## 6. Tests

```bash
pytest -q -p no:cacheprovider
```

The suite (13 tests) covers LLM plan parsing, structural coverage, LLM checkpoint
reflection, planner selection (including YAML rules independent from RAG), diff
normalization, RAG retrieval, approval threshold, and failed-tool retry.

## 7. Docker Compose

```bash
docker compose -f docker-compose.agent.yml up --build
```

This starts PostgreSQL/pgvector and the FastAPI harness. The Java backend must
already be reachable from the container at `host.docker.internal:8080`.

## 8. Key files

| File | Purpose |
|---|---|
| `app/agent/graph.py` | LangGraph plan → decide → execute → decide → finalize |
| `app/agent/planner.py` | LLM/rule planning, reflection prompts, coverage guard |
| `app/llm/client.py` | OpenAI-compatible client, JSON extraction, pacing/retry |
| `app/agent/tools.py` | Java tool registry and failure observations |
| `app/service.py` | upload, run lifecycle, approval, recovery |
| `app/main.py` | FastAPI routes |
| `app/mcp_server.py` | MCP tools |
| `app/rag/` | chunking, hash/OpenAI embeddings, memory/pgvector stores |
| `eval/run_eval.py` | planner/RAG/diff evaluation cases |
