import logging
from backend.models.agent_state import State

logger = logging.getLogger(__name__)

def rejection_node(state: State):
    error = state.get("error_info", {})
    issues = state.get("validation_result", {}).get("issues", [])
    reason = error.get("message") or (issues[0]["message"] if issues else "")
    return {
        "final_response": f"I'm sorry, I can't process that request. {reason}".strip(),
        "status": "rejected",
        "node_status": "success",
    }


def human_review_node(state: State):
    error = state.get("error_info", {})
    return {
        "final_response": "Your message has been flagged for review by our team. We'll get back to you shortly.",
        "status": "escalated",
        "escalation_reason": error.get("message", "Flagged for human review"),
        "node_status": "success",
    }

def error_handler_node(state: State):
    error = state.get("error_info", {})
    retry_count = state.get("retry_count", 0)
    current_node = state.get("current_node", "unknown")

    logger.error(
        f"[error_handler] node={current_node}, "
        f"error_type={error.get('error_type')}, "
        f"message={error.get('message')}, "
        f"retries={retry_count}"
    )

    return {
        "node_status": "failed",
        "current_node": "error_handler",
        "error_info": error,
    }
