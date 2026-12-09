"""The worker agent: a LangGraph tool loop (D89).

    agent  ⇄  tools        the model asks for tools, `ToolNode` runs them, until it answers in text
    agent  →  final        the model asked for tools but none are offered
    tools  →  final        the iteration cap is reached

Every model call is a `HexChatModel` call, so it goes through `ProviderRouter` (provider choice,
retry and fallback, `llm_calls` rows, cost). The graph's own state is the conversation and a
count of tool rounds. Its nodes are hidden from the telemetry handler: the graph as a whole is
the one agent in run events, named after the agent id, and its model and tool calls belong to it.
"""

from collections.abc import Sequence
from typing import Annotated, Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from typing_extensions import TypedDict

# Node metadata `HubCallbackHandler` reads: the node is not shown as an agent of its own.
HIDDEN = {"hex_hidden": True}

FINAL_ANSWER_NOW = (
    "No tools are available at this step. Give your final answer now, as text only, in the "
    "format the task asked for. Do not call any tool."
)

# An agent's loop re-sends the whole conversation on every step, so a file read at step 2 is paid
# for again at steps 3 to 25 (live run: ~50,000 input tokens to write one 60-line file). Results
# older than the last KEEP_RECENT_MESSAGES messages are cut to their first OLD_RESULT_CHARS
# characters; the agent can call the tool again if it needs the rest.
KEEP_RECENT_MESSAGES = 8
OLD_RESULT_CHARS = 300
_SHORTENED = "[older result shortened"


class WorkerState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    # Rounds of tool calls made so far.
    iterations: int
    # Set when the model asked for tools although none are offered: answer in text now.
    final_now: bool


def trim_history(messages: Sequence[BaseMessage]) -> list[BaseMessage]:
    """The conversation with old, long tool results shortened. Same messages in the same order
    (tool calls and their results stay paired); only the text of old results changes."""
    cutoff = len(messages) - KEEP_RECENT_MESSAGES
    trimmed: list[BaseMessage] = []
    for index, message in enumerate(messages):
        if index < cutoff and isinstance(message, ToolMessage):
            text = message.text if isinstance(message.text, str) else str(message.content)
            if len(text) > OLD_RESULT_CHARS and _SHORTENED not in text:
                note = (
                    f"\n… {_SHORTENED} from {len(text)} characters; "
                    "call the tool again if you need the rest]"
                )
                message = message.model_copy(
                    update={"content": text[:OLD_RESULT_CHARS].rstrip() + note}
                )
        trimmed.append(message)
    return trimmed


def final_text(messages: Sequence[BaseMessage]) -> str:
    """The agent's answer: the text of the last AI message that asks for no tool."""
    for message in reversed(messages):
        if isinstance(message, AIMessage) and not message.tool_calls:
            return (message.text if isinstance(message.text, str) else str(message.content)).strip()
    return ""


def build_worker_graph(
    model: BaseChatModel,
    tools: Sequence[BaseTool],
    *,
    max_iterations: int,
    name: str,
) -> CompiledStateGraph:
    """The tool loop for `model` (a `HexChatModel`) and `tools`. After `max_iterations` rounds of
    tool calls, or when the model asks for tools it was not offered, the model is asked once more,
    with no tools, for its final answer as text."""
    bound = model.bind_tools(list(tools)) if tools else model
    tool_node = ToolNode(
        list(tools),
        handle_tool_errors=lambda exc: f"Error: {type(exc).__name__}: {str(exc)[:500]}",
    )

    async def agent(state: WorkerState) -> dict[str, Any]:
        reply = await bound.ainvoke(trim_history(state["messages"]))
        calls = bool(getattr(reply, "tool_calls", None))
        if calls and not tools:
            # Nothing to call: the reply is dropped (it would leave tool calls unanswered in the
            # history) and `final` asks for the answer as text.
            return {"messages": [], "final_now": True}
        return {
            "messages": [reply],
            "iterations": state.get("iterations", 0) + (1 if calls else 0),
        }

    async def final(state: WorkerState) -> dict[str, Any]:
        # The model without tools. A model that answers with tool calls anyway (free DeepSeek did)
        # gives its text, which may be empty; the caller decides what an empty answer means.
        asked = [*trim_history(state["messages"]), HumanMessage(FINAL_ANSWER_NOW)]
        reply = await model.ainvoke(asked)
        text = reply.text if isinstance(reply.text, str) else str(reply.content)
        return {"messages": [AIMessage(content=text)]}

    def after_agent(state: WorkerState) -> str:
        if state.get("final_now"):
            return "final"
        last = state["messages"][-1]
        return "tools" if isinstance(last, AIMessage) and last.tool_calls else END

    def after_tools(state: WorkerState) -> str:
        return "final" if state.get("iterations", 0) >= max_iterations else "agent"

    graph = StateGraph(WorkerState)
    graph.add_node("agent", agent, metadata=HIDDEN)
    graph.add_node("tools", tool_node, metadata=HIDDEN)
    graph.add_node("final", final, metadata=HIDDEN)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent", after_agent, {"tools": "tools", "final": "final", END: END}
    )
    graph.add_conditional_edges("tools", after_tools, {"agent": "agent", "final": "final"})
    graph.add_edge("final", END)
    return graph.compile(name=name)
