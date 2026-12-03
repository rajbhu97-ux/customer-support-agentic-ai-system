import asyncio
from backend.models.agent_state import State
from backend.graph.nodes.safe_node import safe_node
from backend.agents.refund_agent import run_refund_agent


@safe_node("refund_agent", max_retries=2)
def refund_agent_node(state: State):
    return asyncio.run(run_refund_agent(state))