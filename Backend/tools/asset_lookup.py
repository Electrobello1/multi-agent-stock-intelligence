from rapidfuzz import fuzz

from Backend.database.connection import SessionLocal

from Backend.database.Asset_table import Asset


class ProductionTickerResolver:

    def __init__(self):



        # high confidence aliases
        self.aliases = {

            "google": "GOOGL",

            "alphabet": "GOOGL",

            "facebook": "META",

            "meta": "META",

            "tesla": "TSLA",

            "apple": "AAPL",

            "amazon": "AMZN",

            "nvidia": "NVDA",

            "microsoft": "MSFT"
        }

    # ======================================
    # MAIN RESOLVE METHOD
    # ======================================

    def resolve(self, query):
        query = query.lower().strip()

        # A fresh database session for each resolution
        with SessionLocal() as db:
            try:
                # 1. Alias match
                if query in self.aliases:
                    ticker = self.aliases[query]

                    asset = (
                        db.query(Asset)
                        .filter(Asset.symbol == ticker)
                        .first()
                    )

                    if asset:
                        return self.format_result(
                            asset,
                            confidence=100,
                            method="alias",
                        )

                # 2. Exact symbol match
                symbol_match = (
                    db.query(Asset)
                    .filter(Asset.symbol.ilike(query))
                    .first()
                )

                if symbol_match:
                    return self.format_result(
                        symbol_match,
                        confidence=98,
                        method="exact_symbol",
                    )

                # 3. Exact company name match
                exact_name = (
                    db.query(Asset)
                    .filter(Asset.company_name.ilike(f"%{query}%"))
                    .first()
                )

                if exact_name:
                    return self.format_result(
                        exact_name,
                        confidence=95,
                        method="company_name",
                    )

                # 4. Fuzzy match
                all_assets = db.query(Asset).all()

                best_score = 0
                best_asset = None

                for asset in all_assets:
                    if not asset.company_name:
                        continue

                    score = fuzz.ratio(
                        query,
                        asset.company_name.lower(),
                    )

                    if score > best_score:
                        best_score = score
                        best_asset = asset

                if best_score >= 70 and best_asset is not None:
                    return self.format_result(
                        best_asset,
                        confidence=best_score,
                        method="fuzzy",
                    )

                raise AssetNotFoundError(query)

            except Exception:
                db.rollback()
                raise

    # ======================================
    # FORMAT RESULT
    # ======================================
    def format_result(
        self,
        asset,
        confidence,
        method
    ):

        return {

            "ticker": asset.symbol,

            "company_name": asset.company_name,

            "exchange": asset.exchange,

            "asset_type": asset.asset_type,

            "confidence": confidence,

            "resolution_method": method
        }




class AssetNotFoundError(ValueError):

    def __init__(
        self,
        asset_query: str,
        suggestion: str | None = None
    ):
        self.asset_query = asset_query
        self.suggestion = suggestion

        message = (
            f"I couldn't find a company or stock "
            f"matching '{asset_query}'."
        )

        if suggestion:
            message += (
                f" Did you mean '{suggestion}'? "
                f"Please confirm by asking me to "
                f"analyse {suggestion}."
            )
        else:
            message += (
                " Please check the spelling or "
                "enter a valid ticker symbol."
            )

        super().__init__(message)