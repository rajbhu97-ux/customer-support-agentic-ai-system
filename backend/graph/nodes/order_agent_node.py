import asyncio
from backend.models.agent_state import State
from backend.graph.nodes.safe_node import safe_node
from backend.agents.order_agent import run_order_agent

@safe_node("order_agent", max_retries=2)
def order_agent_node(state: State):
    return asyncio.run(run_order_agent(state))