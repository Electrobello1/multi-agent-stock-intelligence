from dataclasses import dataclass

from Backend.Routing.intent import Intent


@dataclass(frozen=True)
class RoutingResult:
    intent: Intent
    asset_query: str | None = None