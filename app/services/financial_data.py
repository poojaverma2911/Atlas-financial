"""
Live financial data. yfinance requires no API key and covers most needs
(prices, fundamentals, news, earnings dates). Finnhub / Alpha Vantage / SEC EDGAR
are used as richer optional sources when API keys are configured.
"""
import httpx
import yfinance as yf
from datetime import datetime

from app.config import settings


def get_quote(symbol: str) -> dict:
    """Current price + day change for a ticker."""
    try:
        t = yf.Ticker(symbol)
        info = t.fast_info
        price = info.get("last_price")
        prev_close = info.get("previous_close")
        change_pct = None
        if price and prev_close:
            change_pct = round((price - prev_close) / prev_close * 100, 2)
        return {
            "symbol": symbol.upper(),
            "price": price,
            "previous_close": prev_close,
            "change_pct": change_pct,
            "currency": info.get("currency"),
            "market_cap": info.get("market_cap"),
        }
    except Exception as e:
        return {"symbol": symbol.upper(), "error": str(e)}


def get_company_overview(symbol: str) -> dict:
    """Business summary, sector, key fundamentals."""
    try:
        t = yf.Ticker(symbol)
        info = t.info
        return {
            "symbol": symbol.upper(),
            "name": info.get("longName") or info.get("shortName"),
            "sector": info.get("sector"),
            "industry": info.get("industry"),
            "summary": info.get("longBusinessSummary"),
            "pe_ratio": info.get("trailingPE"),
            "forward_pe": info.get("forwardPE"),
            "market_cap": info.get("marketCap"),
            "revenue_growth": info.get("revenueGrowth"),
            "profit_margins": info.get("profitMargins"),
            "next_earnings_date": str(info.get("earningsTimestampStart") or ""),
            "analyst_rating": info.get("recommendationKey"),
            "target_mean_price": info.get("targetMeanPrice"),
        }
    except Exception as e:
        return {"symbol": symbol.upper(), "error": str(e)}


def get_recent_news(symbol: str, limit: int = 6) -> list[dict]:
    """Recent headlines for a ticker (used to explain 'why did X move today')."""
    try:
        t = yf.Ticker(symbol)
        news = t.news or []
        out = []
        for n in news[:limit]:
            content = n.get("content", n)  # yfinance schema varies by version
            out.append({
                "title": content.get("title") or n.get("title"),
                "publisher": (content.get("provider") or {}).get("displayName") if isinstance(content.get("provider"), dict) else n.get("publisher"),
                "link": (content.get("canonicalUrl") or {}).get("url") if isinstance(content.get("canonicalUrl"), dict) else n.get("link"),
                "published": content.get("pubDate") or n.get("providerPublishTime"),
            })
        return out
    except Exception as e:
        return [{"error": str(e)}]


def compare_companies(symbols: list[str]) -> list[dict]:
    return [get_company_overview(s) for s in symbols]


def get_sec_filings(symbol_or_cik: str, limit: int = 5) -> list[dict]:
    """Recent SEC filings via EDGAR full-text search (no key required)."""
    try:
        headers = {"User-Agent": settings.sec_edgar_user_agent}
        url = f"https://data.sec.gov/cgi-bin/browse-edgar?action=getcompany&company={symbol_or_cik}&type=10-K&dateb=&owner=include&count={limit}&output=atom"
        resp = httpx.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        return [{"raw_atom_feed": resp.text[:3000]}]
    except Exception as e:
        return [{"error": str(e)}]


def get_market_indices() -> dict:
    """Quick snapshot for morning/evening market briefs."""
    indices = {"S&P 500": "^GSPC", "Nasdaq": "^IXIC", "Dow Jones": "^DJI", "Nifty 50": "^NSEI"}
    return {name: get_quote(sym) for name, sym in indices.items()}
