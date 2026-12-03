import asyncio
from backend.models.agent_state import State
from backend.graph.nodes.safe_node import safe_node
from backend.agents.shipping_agent import run_shipping_agent


@safe_node("shipping_agent", max_retries=2)
def shipping_agent_node(state: State):
    return asyncio.run(run_shipping_agent(state))