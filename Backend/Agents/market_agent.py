
import pandas as pd

from Backend.services.market_data_router import (
    MarketDataRouter
)

from Backend.tools.indicators import (
    calculate_rsi,
    calculate_macd
)


router = MarketDataRouter()


def market_agent(state):

    # =====================================
    # GET RESOLVED ASSET
    # =====================================
    resolved_asset = state["resolved_asset"]

    ticker = resolved_asset["ticker"]

    # =====================================
    # GET HISTORICAL MARKET DATA
    # =====================================
    df = router.get_price_history(
        ticker=ticker,
        period="1y"
    )

    if df is None or df.empty:
        raise ValueError(
            f"No historical price data available for {ticker}"
        )

    # Ensure data is chronologically ordered
    df = df.sort_index()

    # Validate closing price column
    if "Close" not in df.columns:
        raise ValueError(
            f"Historical data for {ticker} "
            "does not contain a Close column."
        )

    # Remove missing/invalid closing prices
    closes = pd.to_numeric(
        df["Close"],
        errors="coerce"
    ).dropna()

    if closes.empty:
        raise ValueError(
            f"No valid closing prices available for {ticker}"
        )

    # =====================================
    # GET LATEST AVAILABLE CLOSING PRICE
    # =====================================
    latest_price = float(closes.iloc[-1])

    latest_date = closes.index[-1]

    price_date = (
        latest_date.isoformat()
        if hasattr(latest_date, "isoformat")
        else str(latest_date)
    )

    # =====================================
    # PRICE HISTORY FOR LLM
    # =====================================
    # Keep the last 7 available daily closes
    # instead of sending the entire year's data.

    recent_prices = [
        {
            "date": (
                date.isoformat()
                if hasattr(date, "isoformat")
                else str(date)
            ),
            "close": float(price)
        }
        for date, price in closes.tail(7).items()
    ]

    # =====================================
    # CALCULATE TECHNICAL INDICATORS
    # =====================================
    rsi = calculate_rsi(df)

    macd = calculate_macd(df)

    # =====================================
    # RETURN MARKET ANALYSIS
    # =====================================
    return {
        "market_analysis": {
            "ticker": ticker,

            "latest_price": latest_price,

            "price_date": price_date,

            "price_type": "historical_close",

            "currency": resolved_asset.get("currency"),

            "price_history": recent_prices,

            "rsi": rsi,

            "macd": macd
        }
    }
