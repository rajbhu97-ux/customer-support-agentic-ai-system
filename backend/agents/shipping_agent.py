import json
import logging
from pathlib import Path
from backend.models.agent_state import State
from backend.resilience.executor_config import resilience_executor
from backend.llm.client import get_llm
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from backend.tools.registry.register_all import register_all_tools

logger = logging.getLogger(__name__)

AGENT_ID = "shipping_agent"
REFUND_PROMPT_PATH = (
    Path(__file__).parent.parent.parent / "config/prompts/shipping_agent.txt"
)


def load_prompt() -> str:
    return REFUND_PROMPT_PATH.read_text()


def build_context(state: State) -> str:
    return json.dumps(
        {
            "customer_message": state.get("user_message")
            or state.get("raw_user_message", ""),
            "intent": state.get("intent"),
            "urgency": state.get("urgency"),
            "sentiment": state.get("sentiment"),
            "entities": state.get("entities", {}),
            "summary": state.get("summary", ""),
        }
    )


async def run_refund_agent(state: State) -> dict:
    tool_registry = register_all_tools()
    tool_map = {
        tool.name: tool.func for tool in tool_registry.list_for_agents(AGENT_ID)
    }

    history = state.get("conversation_history", [])
    message = build_context(state)
    agent_prompt = load_prompt()
    llm = get_llm()
    agent_llm = llm.bind_tools([tool for tool in tool_map.values()])

    messages = (
        [SystemMessage(content=agent_prompt)]
        + history
        + [HumanMessage(content=message)]
    )

    action_taken = []
    max_steps = 5

    for step in range(max_steps):
        response = await resilience_executor.execute(
            "google_llm", agent_llm.ainvoke, messages
        )
        messages.append(response)

        if not response.tool_calls:
            break

        for tool_call in response.tool_calls:
            tool_name = tool_call["name"]
            tool_input = tool_call["args"]
            tool_fun = tool_map.get(tool_name)
            is_allowed, reason = tool_registry.check_access(tool_name, AGENT_ID)
            if not is_allowed:
                action_taken.append({"tool": tool_name, "result": f"Blocked: {reason}"})
                continue
            if tool_registry.is_requires_approval(tool_name):
                action_taken.append(
                    {"tool": tool_name, "result": "Pending human approval"}
                )
                return {
                    "status": "escalated",
                    "actions_taken": actions_taken,
                    "resolution_summary": f"Action '{tool_name}' requires human approval",
                    "data_for_response": {},
                    "escalation_reason": f"Tool '{tool_name}' requires human approval",
                }
            tool_result = await resilience_executor.execute(
                dependency="order_tools", operation=tool_fun, args=(tool_input,)
            )
            action_taken.append({"tool": tool_name, "result": str(tool_result)})
            messages.append(
                ToolMessage(content=str(tool_result), tool_call_id=tool_call["id"])
            )

    raw = response.content.strip() if response.content else "{}"
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = {}

    return {
        "status": parsed.get("status", "resolved"),
        "actions_taken": actions_taken or parsed.get("actions_taken", []),
        "resolution_summary": parsed.get("resolution_summary", ""),
        "data_for_response": parsed.get("data_for_response", {}),
        "escalation_reason": parsed.get("escalation_reason"),
    }
