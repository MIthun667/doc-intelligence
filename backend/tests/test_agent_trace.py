"""Agent runs are traced: every tool call with its input and a preview of its result."""
import pytest
from claude_agent_sdk import AssistantMessage, ResultMessage, ToolResultBlock, ToolUseBlock, UserMessage

from app import llm


def fake_query(messages):
    async def q(prompt, options):
        for m in messages:
            yield m
    return q


async def test_trace_records_tool_calls_and_output(monkeypatch):
    msgs = [
        AssistantMessage(content=[ToolUseBlock(id="t1", name="mcp__docintel__zoom_page", input={"page": 1, "left": 0.5})], model="m"),
        UserMessage(content=[ToolResultBlock(tool_use_id="t1", content=[{"type": "image", "data": "..."}, {"type": "text", "text": "Zoomed"}], is_error=False)]),
        ResultMessage(subtype="success", duration_ms=10, duration_api_ms=5, is_error=False, num_turns=2, session_id="s",
                      total_cost_usd=0.01, structured_output={"decisions": []}),
    ]
    monkeypatch.setattr(llm, "query", fake_query(msgs))
    run = await llm.run_structured("p", None)
    assert run.output == {"decisions": []} and run.cost_usd == 0.01 and run.num_turns == 2
    assert run.tool_calls[0]["tool"] == "zoom_page" and run.tool_calls[0]["result"] == "[page image] Zoomed"


async def test_failed_run_keeps_partial_trace(monkeypatch):
    msgs = [
        AssistantMessage(content=[ToolUseBlock(id="t1", name="mcp__docintel__view_page", input={"page": 1})], model="m"),
        ResultMessage(subtype="error_max_turns", duration_ms=10, duration_api_ms=5, is_error=True, num_turns=12, session_id="s"),
    ]
    monkeypatch.setattr(llm, "query", fake_query(msgs))
    with pytest.raises(llm.AgentRunError) as e:
        await llm.run_structured("p", None)
    assert e.value.partial.tool_calls[0]["tool"] == "view_page"


def test_concurrency_slot_is_bounded(monkeypatch):
    import threading
    import time
    monkeypatch.setattr(llm, "_slots", threading.BoundedSemaphore(2))
    active, peak, lock = [0], [0], threading.Lock()

    def work():
        with llm.llm_slot():
            with lock:
                active[0] += 1; peak[0] = max(peak[0], active[0])
            time.sleep(0.05)
            with lock:
                active[0] -= 1

    threads = [threading.Thread(target=work) for _ in range(6)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert peak[0] == 2
