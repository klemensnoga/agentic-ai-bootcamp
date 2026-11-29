# Agentic AI Bootcamp — Challenge Solution

## Overview

This document describes the solution to the Agentic AI Bootcamp challenge (Lab 6), which involves extending a music store support system into an intelligent e-commerce agent using MCP, LangGraph, agent skills, and NVIDIA NIM.

**Total Score: 16 points** — Assignment 1 (5 pts), Assignment 2 (2 pts), Assignment 3 (4 pts), Assignment 4 (5 pts).

---

## Assignment 1 — Invoice MCP Server (5 pts)

**File:** `mcp-servers/invoice/src/mcp_server_invoice/server_http.py`

### What was implemented

**`handle_list_tools()`** — Returns two `types.Tool` schemas:

- **`invoice_lookup`**: Finds invoice line items for a customer. Required params: `customer_first_name`, `customer_last_name`, `customer_phone`. Optional filters: `track_name`, `album_title`, `artist_name`, `purchase_date_iso_8601`.
- **`invoice_refund`**: Processes a refund. Optional params: `invoice_id` (refund entire invoice) or `invoice_line_ids` (partial refund), plus `mock` (boolean).

Each tool has a JSON Schema with types, descriptions and required fields.

**`handle_call_tool()`** — Routes incoming tool calls by `name`:

- `"invoice_refund"` → delegates to `invoice._invoice_refund(...)`
- `"invoice_lookup"` → delegates to `invoice._invoice_lookup(...)`
- Any other name → raises `ValueError(f"Unknown tool: {name}")`

### Key design decisions

- `mock` defaults to `True` when the caller omits it, so a tool call can never delete data by accident. The refund agent sets `mock` explicitly from the workflow environment (`env == "test"` → mock).
- Missing required lookup arguments raise a `ValueError`, which the MCP SDK surfaces to the client as a tool error rather than a crash.
- The server reads its port from `MCP_PORT` (falling back to `8000`) so several instances can run side by side on a shared host.

---

## Assignment 2 — QNA Agent Skill (2 pts)

**File:** `qna_agent/skills/music-store-assistant/SKILL.md`

### What was implemented

**YAML Frontmatter:**
- `name: music-store-assistant` (matches the directory name, as required by the skill validator)
- `description`: States what the skill covers and when to load it — artists, albums and tracks in the music store Chinook database, including prices and track counts.

**Markdown Body:**
- Schema for the three tables in scope: `Artist`, `Album` and `Track`, with their columns and foreign keys.
- The relationship chain `Artist (one) -> Album (many) -> Track (many)`.
- A worked example query joining all three tables.
- Guidelines for the agent: match names with `LIKE '%value%'`, use `SELECT DISTINCT` on multi-table joins, select `UnitPrice` for price questions and `COUNT(*)` with `GROUP BY` for totals, and always qualify columns with a table alias.

The skill is validated with the repository's own validator (`skills_ref/validator.py`) and must pass with no errors.

---

## Assignment 3 — LLM Workflow (4 pts)

### 3a: MCP HTTP Client

**File:** `llm_workflow/mcp_http_client.py`

Implements `MCPHTTPCLIENT` with:
- **`__init__(self, mcp_server_url)`**: Stores the MCP server URL and initializes an `AsyncExitStack`
- **`connect(self)`**: Creates a `streamablehttp_client`, enters the async context, creates and initializes a `ClientSession`
- **`cleanup(self)`**: Closes the `AsyncExitStack`, cleaning up all resources
- **`__aenter__` / `__aexit__`**: Allow the client to be used with `async with MCPHTTPCLIENT(url) as client:`

### 3b: Workflow Orchestrator

**File:** `llm_workflow/main.py`

**`refund_agent()` enhancements:**
- Lists available tools from the MCP server via `mcp_client.session.list_tools()`
- Converts MCP tools to the OpenAI function calling format (`type: "function"`)
- Sends the conversation plus tools to the NVIDIA NIM LLM with `tool_choice="auto"`
- Handles `stop_reason == 'tool_calls'` by iterating over `response.choices[0].message.tool_calls`
- Dispatches `invoice_refund` and `invoice_lookup` tool calls to the MCP server, setting `mock` from the workflow environment
- Returns formatted responses with refund amounts or lookup results
- Falls back to a clarifying message for an unsupported tool name or an empty tool-call list, so the node can never fail with an unbound result

**`create_workflow()`:**
```
START → intent_classifier → qna_agent → compile_followup → END
                          ↘ refund_agent ↗
```
- `intent_classifier` uses `Command(goto=...)` for dynamic routing based on intent, and interrupts for human input when the intent is unknown
- `compile_followup` ensures the `followup` key is set before completion

---

## Assignment 4 — NeMo Agent Toolkit (5 pts)

**File:** `nemo_agent_toolkit/workflow.yaml`

### Configuration

```yaml
function_groups:
  invoice_mcp:
    _type: mcp_client
    server:
      transport: streamable-http
      url: "http://127.0.0.1:${MCP_PORT:-8000}/mcp/"

llms:
  nim_llm:
    _type: nim
    model_name: openai/gpt-oss-120b
    base_url: https://integrate.api.nvidia.com/v1
    api_key: ${NVIDIA_API_KEY}
    temperature: 0.0
    max_tokens: 1024

workflow:
  _type: react_agent
  tool_names: [invoice_mcp]
  llm_name: nim_llm
  verbose: true
  retry_parsing_errors: true
  parse_agent_response_max_retries: 3
```

### Components
1. **MCP Client function group** (`invoice_mcp`) — connects to the invoice MCP server via Streamable HTTP transport. The URL interpolates `MCP_PORT` with a default of `8000`, so it matches whichever port the server was started on.
2. **LLM** (`nim_llm`) — NVIDIA NIM endpoint with `gpt-oss-120b`, reading the key from the `NVIDIA_API_KEY` environment variable.
3. **ReAct Agent** — uses the MCP tools and LLM to answer invoice-related questions, with up to 3 retry attempts.

---

## Verification

The solution was checked locally:

- `workflow.yaml` loads and validates against the NeMo Agent Toolkit `Config` schema (`nat.runtime.loader.load_config`), and `${MCP_PORT:-8000}` resolves correctly both when `MCP_PORT` is set and when it is unset.
- The invoice MCP server honours `MCP_PORT`, and the repository's own test (`mcp-server-invoice-test`) returns the expected invoice lines for a customer/artist lookup.
- Tool behaviour was exercised directly against the running server: `invoice_lookup` with valid, invalid and empty-result arguments, `invoice_refund` with and without an explicit `mock` flag, and an unknown tool name. A refund without an explicit `mock` argument is a no-op by default and leaves the database unchanged.

---

## Submission

Generate the submission zip:

```bash
cd challenge
./create-zip.sh
```

This produces `submission.zip` containing:

```
submission/
├── llm-workflow/
│   ├── main.py
│   └── mcp_http_client.py
├── mcp-servers/invoice/
│   └── server_http.py
├── nemo-agent-toolkit/
│   └── workflow.yaml
└── qna_agent/
    └── SKILL.md
```
