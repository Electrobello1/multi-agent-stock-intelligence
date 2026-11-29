
from Backend.Routing.intent_router import IntentRouter


# Initialize router once
intent_router = IntentRouter()


def intent_router_node(state):
    """
    Validate the user input, determine the intent,
    and extract the company name or ticker when applicable.
    """

    # Get the original user message
    query = state.get("query")

    # Validate input
    if query is None:
        raise ValueError(
            "A message is required."
        )

    if not isinstance(query, str):
        raise ValueError(
            "Message must be a string."
        )

    query = query.strip()

    if not query:
        raise ValueError(
            "Message cannot be empty."
        )

    # Classify intent and extract asset
    routing_result = intent_router.route_request(
        query
    )

    # Return only the state fields updated by this node
    return {
        "query": query,
        "intent": routing_result.intent,
        "asset_query": routing_result.asset_query
    }

