# AI prompts and AI-assisted development

## Prompts used by the application

| File | Used by |
|---|---|
| `backend/prompts/extraction.md` | Structured invoice extraction (system prompt) |
| `backend/prompts/vision_transcribe.md` | Claude vision fallback for low-confidence OCR pages |
| `backend/prompts/verifier_agent.md` | Verification agent (Claude Agent SDK) system prompt |
| `backend/app/agent/tools.py` | MCP tool descriptions the agent sees |

The output schemas (`ExtractionResult` in `app/schemas.py`, `CROSS_CHECK_SCHEMA` and `RESOLVE_SCHEMA` in
`app/agent/verifier.py`) are part of the prompt contract.

## AI-assisted development

<!-- Fill this in honestly before submitting: which tools you used, for which parts, and what you
reviewed, changed or tested yourself. Example structure below. -->

- Tool(s) used:
- Parts generated with AI assistance:
- Parts written or substantially changed by hand:
- How AI-generated code was checked (tests, review, manual runs):
