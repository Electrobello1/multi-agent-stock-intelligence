
import re

from Backend.Routing.intent import Intent


class RuleRouter:
    """
    Fast classification for high-confidence requests.

    Ambiguous investment questions are left to
    the LLM instead of forcing a classification.
    """

    REPORT_PATTERNS = [
        r"\banaly[sz]e\b",
        r"\banalysis\b",
        r"\bevaluate\b",
        r"\bresearch\b",
        r"\breview\b",
        r"\btechnical analysis\b",
        r"\bfundamental analysis\b",
        r"\b(?:stock|share)\s+price\b",
        r"\bprice\s+of\b",
    ]

    RECOMMEND_PATTERNS = [
        r"^\s*(?:please\s+)?(?:recommend|suggest)\s+"
        r"(?:me\s+)?(?:(?:some|a|an|the|\d+)\s+)?"
        r"(?:(?:good|best|top|dividend|growth|tech)\s+)?"
        r"(?:stocks?|shares?|companies)\b",

        r"^\s*which\s+(?:stocks?|compan(?:y|ies))"
        r"\s+should i\b",

        r"^\s*where should i invest\b",
        r"\binvestment ideas\b",
        r"\bbest stocks?\b",
    ]

    CHAT_PATTERNS = [
        r"\bwhy did you\b",
        r"\bhelp me understand\b",
        r"\b(?:explain|clarify)\s+"
        r"(?:my|the|your)\s+"
        r"(?:previous|last|earlier)\b",
        r"\bwhat (?:is|does)\s+"
        r"(?:rsi|macd|p/e|pe ratio)\b",
    ]

    SIMPLE_ASSET_PATTERN = re.compile(
        r"^\s*(?:please\s+)?"
        r"(?:(?:i\s+(?:want|need)\s+to|"
        r"can you|could you)\s+)?"
        r"(?:analy[sz]e|evaluate|research|review|assess)"
        r"\s+(?:the\s+)?(?:stock\s+of\s+)?"
        r"(?P<asset>[A-Za-z0-9][A-Za-z0-9 .&'-]*?)"
        r"(?:\s+(?:stock|shares))?\s*[?.!]*$",
        re.IGNORECASE
    )

    def route(self, message: str) -> Intent:
        if not isinstance(message, str) or not message.strip():
            return Intent.UNKNOWN

        text = message.strip()

        # Clear requests for stock suggestions.
        if any(
            re.search(pattern, text, re.IGNORECASE)
            for pattern in self.RECOMMEND_PATTERNS
        ):
            return Intent.RECOMMEND

        # New analysis or price requests.
        if any(
            re.search(pattern, text, re.IGNORECASE)
            for pattern in self.REPORT_PATTERNS
        ):
            return Intent.REPORT

        # Clearly conversational questions.
        if any(
            re.search(pattern, text, re.IGNORECASE)
            for pattern in self.CHAT_PATTERNS
        ):
            return Intent.CHAT

        # return Intent.UNKNOWN

    def extract_simple_asset(self, message: str) -> str | None:
        """
        Extract asset only from simple, unambiguous
        analysis instructions.
        """

        match = self.SIMPLE_ASSET_PATTERN.fullmatch(
            message.strip()
        )

        if not match:
            return None

        asset = match.group("asset").strip()

        # Do not send multiple companies as one asset.
        if re.search(
            r"\b(?:and|or|versus|vs)\b|,",
            asset,
            re.IGNORECASE
        ):
            return None

        return asset or None
