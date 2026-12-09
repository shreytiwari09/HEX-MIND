"""The worker agent's LangGraph tool loop on its own (no database, a scripted router)."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool

from app.agents.chat_model import HexChatModel
from app.agents.worker_graph import FINAL_ANSWER_NOW, build_worker_graph, final_text
from app.providers.base import LLMResult, ToolCall
from app.providers.router import CallContext


class Router:
    """Answers each request with the next result; remembers the requests."""

    def __init__(self, results: list[LLMResult]) -> None:
        self.results, self.requests = results, []

    async def complete(self, request, ctx):
        self.requests.append(request)
        return self.results.pop(0)


def result(content: str | None = None, calls: list[ToolCall] | None = None) -> LLMResult:
    return LLMResult(
        provider="p", model="m", content=content, tool_calls=calls or [],
        input_tokens=1, output_tokens=1, latency_ms=1, est_cost_usd=None, attempts=1, error=None,
    )  # fmt: skip


def call(n: int, extra: dict | None = None) -> ToolCall:
    return ToolCall(id=f"c{n}", name="read_file", arguments={"path": f"f{n}.js"}, extra=extra)


def read_tool(boom: bool = False) -> StructuredTool:
    async def read_file(path: str) -> str:
        """Read a file."""
        if boom:
            raise RuntimeError("disk on fire")
        return f"content of {path} " + "x" * 400

    return StructuredTool.from_function(coroutine=read_file, name="read_file")


async def run(router: Router, tools: list, *, max_iterations: int = 5) -> dict:
    model = HexChatModel(router=router, ctx=CallContext(), purpose="coder")  # type: ignore[arg-type]
    graph = build_worker_graph(model, tools, max_iterations=max_iterations, name="worker")
    return await graph.ainvoke(
        {
            "messages": [SystemMessage("You are a builder."), HumanMessage("Do it.")],
            "iterations": 0,
            "final_now": False,
        }
    )


async def test_an_answer_without_tool_calls_ends_the_loop() -> None:
    router = Router([result(calls=[call(1)]), result(content="all done")])

    state = await run(router, [read_tool()])

    assert final_text(state["messages"]) == "all done"
    assert state["iterations"] == 1 and len(router.requests) == 2
    assert router.requests[1].messages[-1].role == "tool"  # the result went back to the model


async def test_the_iteration_cap_forces_a_final_answer_without_tools() -> None:
    # A model that never stops asking for tools: after 3 rounds it is asked, once, for its answer.
    router = Router([result(calls=[call(i)]) for i in range(3)] + [result(content="best effort")])

    state = await run(router, [read_tool()], max_iterations=3)

    assert final_text(state["messages"]) == "best effort"
    assert state["iterations"] == 3 and len(router.requests) == 4
    last = router.requests[-1]
    assert last.tools is None and last.messages[-1].content == FINAL_ANSWER_NOW
    assert all(r.tools for r in router.requests[:3])
    # Every tool call was answered before the final question, so providers accept the history.
    asked = [c.id for m in last.messages for c in m.tool_calls or []]
    answered = [m.tool_call_id for m in last.messages if m.role == "tool"]
    assert asked == answered == ["c0", "c1", "c2"]


async def test_a_tool_that_fails_tells_the_model_instead_of_ending_the_job() -> None:
    router = Router([result(calls=[call(1)]), result(content="could not read it")])

    state = await run(router, [read_tool(boom=True)])

    tool_message = next(m for m in state["messages"] if isinstance(m, ToolMessage))
    assert "RuntimeError: disk on fire" in tool_message.text
    assert final_text(state["messages"]) == "could not read it"


async def test_provider_extras_such_as_gemini_thought_signatures_go_back_with_the_history() -> None:
    signature = {"google": {"thought_signature": "sig-1"}}
    router = Router([result(calls=[call(1, extra=signature)]), result(content="done")])

    await run(router, [read_tool()])

    [asked] = [c for m in router.requests[1].messages for c in m.tool_calls or []]
    assert asked.extra == signature


async def test_old_long_tool_results_are_shortened_in_what_the_model_is_sent() -> None:
    rounds = 8
    router = Router([result(calls=[call(i)]) for i in range(rounds)] + [result(content="done")])

    state = await run(router, [read_tool()], max_iterations=20)

    sent = [m.content or "" for m in router.requests[-1].messages if m.role == "tool"]
    assert any("older result shortened" in text for text in sent)
    assert "older result shortened" not in sent[-1]  # the newest result is whole
    # The state keeps the full results; only the request was trimmed.
    kept = [m.text for m in state["messages"] if isinstance(m, ToolMessage)]
    assert all("shortened" not in text for text in kept)


@pytest.mark.parametrize("tools", [[read_tool()], []])
async def test_a_text_answer_is_returned_whatever_the_tools(tools: list) -> None:
    router = Router([result(content="no tools needed")])

    state = await run(router, tools)

    assert final_text(state["messages"]) == "no tools needed"
    assert isinstance(state["messages"][-1], AIMessage)
