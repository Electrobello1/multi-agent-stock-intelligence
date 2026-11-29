from Backend.Routing.intent import Intent
from Backend.Routing.rule_router import RuleRouter
from Backend.Routing.llm_router import LLMRouter
from Backend.Routing.routing_result import RoutingResult


class IntentRouter:

    def __init__(self):
        self.rule_router = RuleRouter()
        self.llm_router = LLMRouter()

    def route_request(self, message: str) -> RoutingResult:

        rule_intent = self.rule_router.route(message)

        # A simple analysis request:
        # classify and extract without the LLM.
        if rule_intent == Intent.REPORT:

            asset = self.rule_router.extract_simple_asset(
                message
            )

            if asset:
                return RoutingResult(
                    intent=Intent.REPORT,
                    asset_query=asset
                )

            # Complex analysis instructions
            # need structured LLM extraction.
            return self.llm_router.route_request(message)

        # Clear conversational or recommendation requests.
        if rule_intent in (Intent.CHAT, Intent.RECOMMEND):
            return RoutingResult(
                intent=rule_intent,
                asset_query=None
            )

        # Ambiguous requests:
        # classify intent and extract asset together.
        return self.llm_router.route_request(message)

    def route(self, message: str) -> Intent:
        """
        Backward-compatible intent-only interface.
        """
        return self.route_request(message).intent