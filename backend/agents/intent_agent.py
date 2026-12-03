import json
import logging
from pathlib import Path
from backend.models.agent_state import State
from backend.llm.client import get_llm
from langchain_core.messages import HumanMessage, SystemMessage
from backend.resilience.executor_config import resilience_executor

logger = logging.getLogger(__name__)
INTENT_PROMPT_PATH = (
    Path(__file__).parent.parent.parent / "config/prompts/intent_agent.txt"
)


def load_prompt() -> str:
    return INTENT_PROMPT_PATH.read_text()


async def run_intent_agent(state: State) -> dict:
    user_message = state.get("user_message") or state.get("raw_user_message")
    history = state.get("conversation_history", [])
    prompt = load_prompt()
    llm = get_llm()

    messages = (
        [SystemMessage(content=prompt)] + history + [HumanMessage(content=user_message)]
    )
    response = await resilience_executor.execute("gemini_llm", llm.ainvoke, messages)

    raw = response.content.strip()

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        logger.error(f"Intent agent returned invalid JSON: {raw}")
        raise ValueError(f"Intent agent returned invalid JSON: {raw}")
    return {
        "intent": parsed.get("intent", "OTHER"),
        "confidence": parsed.get("confidence", 0.0),
        "urgency": parsed.get("urgency", "MEDIUM"),
        "sentiment": parsed.get("sentiment", "NEUTRAL"),
        "entities": parsed.get("entities", {}),
        "summary": parsed.get("summary", ""),
    }
