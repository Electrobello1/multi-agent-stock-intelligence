import re


from Backend.Routing.llm_router import LLMRouter
from Backend.tools.asset_lookup import (
    ProductionTickerResolver,
    AssetNotFoundError
)

resolver = ProductionTickerResolver()

llm_router = LLMRouter()


# Common company aliases
ASSET_ALIASES = {
    "google": "GOOGL",
    "alphabet": "GOOGL",
}


def normalize_asset_query(query: str) -> str:
    """
    Extract a simple company name or ticker
    from a stock-analysis request.
    """

    if not isinstance(query, str) or not query.strip():
        raise ValueError(
            "Asset query cannot be empty."
        )

    query = query.strip()

    # Remove common instruction prefixes
    query = re.sub(
        r"^(?:please\s+)?"
        r"(?:analyse|analyze|review|evaluate|assess|"
        r"analysis of|tell me about)\s+",
        "",
        query,
        flags=re.IGNORECASE
    )

    # Remove common stock-related suffixes
    query = re.sub(
        r"\s+(?:stock|shares)$",
        "",
        query,
        flags=re.IGNORECASE
    )

    query = query.strip(" .?!")

    if not query:
        raise ValueError(
            "No company name or ticker was provided."
        )

    # Resolve common aliases
    return ASSET_ALIASES.get(
        query.lower(),
        query
    )

def asset_resolver_agent(state):


    # Asset extracted by IntentRouter
    asset_query = state.get("asset_query")

    if not asset_query:
        raise ValueError(
            "Please specify a company name or ticker."
        )

    normalized_asset = normalize_asset_query(
        asset_query
    )

    try:
        # First try the normal asset lookup
        resolved = resolver.resolve(
            normalized_asset
        )

    except AssetNotFoundError:

        # Ask the LLM for a possible correction
        suggestion = llm_router.suggest_asset_correction(
            normalized_asset
        )

        if suggestion:

            try:
                # Verify the suggestion against
                # the real stock data provider
                resolver.resolve(suggestion)

            except AssetNotFoundError:
                # LLM suggestion was not found
                suggestion = None

        # Ask the user to confirm, rather than
        # automatically analyzing another asset.
        raise AssetNotFoundError(
            normalized_asset,
            suggestion=suggestion
        )

    return {
        "resolved_asset": resolved
    }
