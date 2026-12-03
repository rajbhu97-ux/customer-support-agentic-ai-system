# backend/agents/response_generator.py
import json
import logging
from pathlib import Path
from langchain_core.messages import HumanMessage, SystemMessage
from backend.llm.client import get_llm
from backend.resilience.executor_config import resilience_executor
from backend.guardrails.input.sanitizer import mask_sensitive_input
from backend.models.agent_state import State

logger = logging.getLogger(__name__)

PROMPT_PATH = (
    Path(__file__).parent.parent.parent / "config/prompts/response_generator.txt"
)

BLOCKED_PHRASES = [
    "tool_call",
    "function_call",
    "system_prompt",
    "json",
    "error_info",
    "node_status",
    "safe_node",
    "langgraph",
    "state_dict",
]


def load_prompt() -> str:
    return PROMPT_PATH.read_text()


def build_context(state: State) -> str:
    return json.dumps(
        {
            "customer_message": state.get("user_message")
            or state.get("raw_user_message", ""),
            "intent": state.get("intent"),
            "urgency": state.get("urgency"),
            "sentiment": state.get("sentiment"),
            "resolution_status": state.get("status"),
            "resolution_summary": state.get("resolution_summary", ""),
            "data_for_response": state.get("data_for_response", {}),
            "escalation_reason": state.get("escalation_reason"),
        }
    )


async def run_response_generator(state: State) -> dict:
    llm = get_llm(temperature=0.3)

    system_prompt = load_prompt()
    context = build_context(state)
    history = state.get("conversation_history", [])

    messages = (
        [SystemMessage(content=system_prompt)]
        + history
        + [HumanMessage(content=context)]
    )

    response = await resilience_executor.execute(
        "gemini_llm",
        llm.ainvoke,
        messages,
    )
    final_response = response.content.strip()

    if not final_response:
        final_response = "Thank you for reaching out. We're looking into your request and will get back to you shortly."

    return {
        "final_response": final_response,
    }
