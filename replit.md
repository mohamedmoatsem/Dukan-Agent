# DukanAgent — دكان إيجنت

A multi-agent retail AI system that understands local Arabic dialects (Saudi, Egyptian, UAE) for e-commerce. Detects dialect automatically, extracts customer intent, queries live inventory via an MCP Server, and responds in the customer's own dialect.

## Run & Operate

### DukanAgent (Python)

```bash
# Run the full hackathon demo (all 7 scenarios: Dialects, Memory, Vision, TTS)
python dukan_agent/main.py
#   1 — Full demo (7 scenarios)
#   2 — Interactive chat (memory + optional TTS)
#   5 — Memory demo only
#   6 — Vision demo (image → Gemini → price)
#   7 — TTS demo (text → speech in 3 dialects)

# Run tests (no API key needed; Vision + TTS use mocks)
python -m pytest dukan_agent/tests/ -v   # 92 tests: dialect / security / memory / vision / TTS

# Run MCP Server standalone (stdio transport)
python dukan_agent/mcp_server/mcp_server.py
```

### API Server (Node.js)

- `pnpm --filter @workspace/api-server run dev` — run the API server (port 5000)
- `pnpm run typecheck` — full typecheck across all packages
- `pnpm run build` — typecheck + build all packages
- `pnpm --filter @workspace/api-spec run codegen` — regenerate API hooks and Zod schemas from the OpenAPI spec
- `pnpm --filter @workspace/db run push` — push DB schema changes (dev only)
- Required env: `DATABASE_URL` — Postgres connection string

## Stack

### DukanAgent (Python)
- Python 3.11
- Google ADK + google-genai SDK (Gemini 2.5 Flash)
- MCP (FastMCP — stdio transport)
- Replit AI Integrations for Gemini (no personal API key required)

### API Server (Node.js)
- pnpm workspaces, Node.js 24, TypeScript 5.9
- API: Express 5
- DB: PostgreSQL + Drizzle ORM
- Validation: Zod (`zod/v4`), `drizzle-zod`
- API codegen: Orval (from OpenAPI spec)
- Build: esbuild (CJS bundle)

## Where things live

```
dukan_agent/
├── main.py                    # Entry point — run this
├── agents/
│   ├── gatekeeper_agent.py    # Router agent: dialect + intent + entities → response
│   └── operations_agent.py    # Backend agent: inventory + shipping queries
├── mcp_server/
│   ├── mcp_server.py          # MCP Server (FastMCP, stdio transport)
│   ├── products_db.csv        # Product catalog (7 items)
│   └── shipping_rates.json    # Shipping rates for 6 cities
├── tools/
│   ├── inventory_tools.py     # Direct product lookup helpers
│   └── shipping_tools.py      # Direct shipping rate helpers
├── security/
│   ├── data_masking.py        # PII masking (phones, addresses, cards)
│   └── input_sanitization.py  # Prompt injection detection
├── utils/
│   ├── dialect_detector.py    # Keyword-based dialect detection
│   └── response_formatter.py  # Dialect-aware Arabic response templates
└── tests/
    ├── test_dialect_switch.py  # 17 tests: detection + Antigravity + formatter
    └── test_security.py        # 19 tests: masking + injection blocking
```

## Architecture decisions

- **Gatekeeper + Operations separation**: Gatekeeper handles all customer-facing language and routing; Operations Agent never talks to users, only returns structured data. Keeps LLM prompts clean and security boundary clear.
- **Keyword-first dialect detection**: Keyword/pattern matching runs before the LLM call — handles greetings and dialect switches with zero latency and zero API cost.
- **Antigravity feature**: Mid-conversation dialect switching via trigger phrases ("باللهجة المصرية") that intercept before LLM extraction, allowing instant dialect changes.
- **MCP Server on stdio**: Uses FastMCP stdio transport so the server can be launched as a subprocess from any ADK agent without a network dependency.
- **Replit AI Integrations for Gemini**: Uses `AI_INTEGRATIONS_GEMINI_BASE_URL` + `AI_INTEGRATIONS_GEMINI_API_KEY` — no personal Google API key required; billed to Replit credits.

## Product

- **7 products** in Arabic/English catalog with SAR pricing and stock levels
- **6 cities** with shipping rates (Saudi, Egypt, UAE) including free-shipping thresholds
- **3 dialects**: Saudi, Egyptian, Emirati with distinct greeting/response styles
- **4 intents**: price_inquiry, purchase_request, shipping_check, order_tracking
- **Security layer**: PII masking + injection blocking applied to every message

## User preferences

_Populate as you build — explicit user instructions worth remembering across sessions._

## Gotchas

- The Gemini client is configured to use Replit's proxy via `AI_INTEGRATIONS_GEMINI_BASE_URL`. If the base URL env var is missing, the client falls back to direct Gemini API (which will fail without a real key).
- Always run tests from the workspace root: `python -m pytest dukan_agent/tests/ -v`
- MCP Server uses stdio transport — don't try to call it via HTTP; it communicates through stdin/stdout.

## Pointers

- See `dukan_agent/README.md` for full architecture diagram, demo script, and security details
- See the `pnpm-workspace` skill for Node.js workspace structure, TypeScript setup, and package details
