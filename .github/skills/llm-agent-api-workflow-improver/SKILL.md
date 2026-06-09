---
name: llm-agent-api-workflow-improver
description: 'Improve FastAPI LLM agent project incrementally. Use when: enhancing API stability, refactoring agent logic, hardening security, improving validations, fixing bugs, or adding robust tests. Guides code inspection → targeted improvements → validation → documentation.'
argument-hint: 'Describe the improvement area (security, stability, performance, validations, tests) or specific issue to address.'
user-invocable: true
---

# LLM Agent API Workflow Improver

Skill for **incremental, production-focused improvements** to a FastAPI-based LLM agent project with PDF handling, chat UI, log monitoring, and tool calling.

## Project Architecture

- **API Server**: FastAPI on port 8000 (main chat API + frontend)
- **Log Monitor**: WebSocket server on port 8001
- **Backend**: `backend/app/` (FastAPI app, LLM client, agent loop, tools, services)
- **Workspace**: `backend/workspace/` (PDFs, logs, files)
- **Frontend**: Embedded in API or served from `frontend/`
- **Agent**: Tool-calling loop (max 10 iterations per request)
- **LLM Client**: OpenAI-compatible (Groq, Ollama, OpenAI, others)
- **Scripts**: Windows support (`start.bat`, `check.bat`, `run_dev.py`, `verify.py`)

## Non-Negotiable Principles

1. **Functionality First**: Every change must preserve working features
2. **Incremental Steps**: One focused improvement per session, not massive refactors
3. **Test-Driven Validation**: Run `pytest`, `verify.py`, `check.bat` before/after changes
4. **No Breaking Changes**: Preserve endpoints, contracts, and frontend compatibility
5. **Security-Conscious**: No API keys in logs, prevent path traversal, validate all inputs
6. **Windows Compatibility**: Maintain `.bat` scripts and path handling
7. **Clear Documentation**: Explain *what* changed, *why*, and *how to verify*

## Improvement Workflow

### Phase 1: Inspection & Planning
1. **Understand Current State**
   - Read relevant files (see [Key Files](#key-files) section)
   - Trace execution flow (e.g., how a chat request flows through agent loop)
   - Identify pain points or gaps

2. **Propose Specific Improvement**
   - State the problem clearly
   - Explain impact on functionality, security, maintainability, or robustness
   - Show *one* targeted change, not a bulk refactor

3. **Verify Feasibility**
   - Check if change affects other components
   - Ensure tests won't require large rewrites
   - Confirm Windows scripts remain functional

### Phase 2: Safe Implementation
1. **Apply Minimal Changes**
   - Use small, reviewable edits
   - Batch related edits in single replace operations
   - Preserve formatting and style

2. **Update Tests if Needed**
   - Add tests for new validation or edge cases
   - Mock external dependencies (LLM, file system)
   - Don't break existing test contracts

3. **Update Documentation**
   - Update relevant `.md` files if behavior changes
   - Keep tone practical and usage-focused
   - Explain *how to run* or *what changed*, not academic details

### Phase 3: Validation
1. **Automated Checks**
   ```bash
   # Python tests (unit + integration)
   pytest tests/ -v
   
   # Project verification (config, imports, structure)
   python scripts/verify.py
   
   # Windows compatibility check
   check.bat
   ```

2. **Manual Smoke Tests** (if needed)
   - Start API: `start.bat` or `python scripts/run_dev.py`
   - Test chat flow manually
   - Check logs appear in log monitor

3. **Report Results**
   - Paste test output
   - Note any failures or warnings
   - Link files modified

## Improvement Priorities

1. **Functionality**: Project runs reliably end-to-end
2. **Maintainability**: Code is readable, modular, well-documented
3. **Agent Robustness**: Agent loop handles edge cases, no infinite loops
4. **Tool Validation**: Input validation, no path traversal, safe file operations
5. **PDF Security**: Safe upload, extraction, no arbitrary file read
6. **Logging**: Logs work correctly, no sensitive data leakage
7. **Frontend Stability**: Chat UI, reconnections, error display
8. **Test Coverage**: Unit tests for core logic, mocked LLM/files
9. **Documentation**: Clear setup, architecture, usage for handoff

## Areas for Improvement

Review for these specific issues:

**Separation of Concerns**
- Is any file doing too much? Split responsibilities.
- Example: `client.py` should not handle caching; `logging_hub.py` should not validate requests.

**Input Validation**
- All user inputs validated before processing
- File paths sanitized (no `../` traversal)
- Request payloads match schema

**Error Handling**
- Exceptions caught and logged appropriately
- No silent failures or bare `except` clauses
- User-facing errors distinguish from server errors

**Security**
- No API keys, tokens, or credentials in logs
- CORS configured correctly
- Rate limiting enforced
- File operations restricted to workspace

**Agent Loop**
- Max iterations enforced (already 10)
- Circular tool calls detected or prevented
- Tool output handled robustly

**Testing**
- Unit tests mock LLM and file I/O
- Edge cases covered (empty PDFs, large payloads, network errors)
- No flaky tests

**Windows Compatibility**
- Paths use `/` or `\\` consistently
- Scripts handle both `.bat` and Python paths
- Ensure temp file cleanup

## Key Files

Reference these before making changes:

| File | Purpose |
|------|---------|
| `DOCUMENTACION.md` | Project overview (Spanish) |
| `README.md` | Project setup and usage |
| `backend/API_DOCUMENTATION.md` | API endpoints and contracts |
| `backend/app/main.py` | FastAPI app setup, routes |
| `backend/app/config.py` | Configuration, env vars |
| `backend/app/agent/loop.py` | Tool-calling loop (max 10 iterations) |
| `backend/app/agent/tools/registry.py` | Tool definitions and execution |
| `backend/app/llm/client.py` | LLM provider client (OpenAI-compatible) |
| `backend/app/services/documents.py` | PDF upload, extraction, retrieval |
| `backend/app/models/schemas.py` | Request/response schemas |
| `backend/app/logging_hub.py` | Log aggregation and WebSocket broadcast |
| `backend/app/log_files.py` | Disk log management |
| `backend/app/log_viewer.py` | Log filtering and retrieval |
| `backend/app/middleware/request_logging.py` | Request/response logging |
| `backend/app/exceptions.py` | Custom exceptions |
| `backend/app/validators.py` | Input validation helpers |
| `backend/tests/` | Unit and integration tests |
| `backend/scripts/verify.py` | Project verification script |
| `backend/scripts/run_dev.py` | Development server launcher |

## Rules & Constraints

- ❌ **Do NOT** change public endpoints without clear justification
- ❌ **Do NOT** break frontend or existing tests
- ❌ **Do NOT** delete tests; only enhance or fix
- ❌ **Do NOT** mock/fake LLM in production code; only in tests
- ❌ **Do NOT** change workspace location without updating all references
- ❌ **Do NOT** log credentials, API keys, or sensitive data
- ❌ **Do NOT** make changes purely for aesthetics
- ❌ **Do NOT** turn documentation into academic writing
- ✅ **DO** keep feedback practical and implementation-focused
- ✅ **DO** validate changes before committing
- ✅ **DO** explain tradeoffs and limitations

## Response Template

After each improvement, respond with:

```
## Improvement Summary

**Problem**: [What was wrong or could be better]

**Solution**: [Specific change made]

**Files Modified**: 
- [file.py](file.py)
- [file2.py](file2.py#L10-L20)

**Tests Executed**:
```bash
# Test command output here
```

**Result**: ✅ All tests pass / ⚠️ [Specific issue] / ❌ [Blocker]

**Remaining Work**: [What's left, if anything]
```

## Example Usage

- `/llm-agent-api-workflow-improver Improve input validation in chat endpoint`
- `/llm-agent-api-workflow-improver Harden PDF upload security against path traversal`
- `/llm-agent-api-workflow-improver Add unit tests for tool registry with mock LLM`
- `/llm-agent-api-workflow-improver Fix agent loop to prevent circular tool calls`
- `/llm-agent-api-workflow-improver Review and improve error handling in main.py`

## Next Steps

Once a skill improvement is complete:
1. Review the summary against project priorities
2. Suggest related improvements to tackle next
3. Ask about blocking issues or tech debt to prioritize
