import requests
import os
import time
import base64
from urllib.parse import urlparse
from dotenv import load_dotenv
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import serialization

# AUTOMATICALLY LOAD CREDENTIALS FROM .ENV FILE
_BOT_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BOT_DIR, ".env"))

class KalshiClient:
    def __init__(self, mock_mode: bool = None):
        # THE CORRECT PRODUCTION CONFIGURATION
        self.environment = os.getenv("KALSHI_ENVIRONMENT", "live").lower()
        if self.environment == "demo":
            self.base_url = "https://demo-api.kalshi.co/trade-api/v2"
        else:
            self.base_url = "https://api.elections.kalshi.com/trade-api/v2"
        
        self.key_id = os.getenv("KALSHI_KEY_ID")
        self.private_key_path = os.getenv("KALSHI_PRIVATE_KEY_PATH")
        self.private_key_content = os.getenv("KALSHI_PRIVATE_KEY")
        
        # 1. Determine intent
        if mock_mode is not None:
            self.mock_mode = mock_mode
        else:
            # Default intent: live (fails if credentials missing)
            self.mock_mode = False 
        
        # 2. Attempt real authentication if not forced into mock mode
        if not self.mock_mode:
            if not self.key_id:
                raise ValueError("KALSHI_KEY_ID not found. Authentication required.")

            if self.private_key_content:
                try:
                    # Clean up common environment variable noise (escaped newlines)
                    key_data = self.private_key_content.replace("\\n", "\n").encode('utf-8')
                    self.private_key = serialization.load_pem_private_key(
                        key_data,
                        password=None
                    )
                except Exception as e:
                    raise RuntimeError(f"Failed to load private key from KALSHI_PRIVATE_KEY content: {e}")
            elif self.private_key_path:
                if not os.path.exists(self.private_key_path):
                    raise FileNotFoundError(f"Kalshi key not found at path: {self.private_key_path}")
                try:
                    with open(self.private_key_path, "rb") as key_file:
                        self.private_key = serialization.load_pem_private_key(
                            key_file.read(),
                            password=None
                        )
                except Exception as e:
                    raise RuntimeError(f"Failed to load private key from file {self.private_key_path}: {e}")
            else:
                raise ValueError("No Kalshi private key provided (use KALSHI_PRIVATE_KEY or KALSHI_PRIVATE_KEY_PATH).")
        
        # 3. Ensure private_key is ALWAYS present to avoid AttributeError, even in mock mode
        if not self.mock_mode and not hasattr(self, 'private_key'):
             raise RuntimeError("Critical error: Mock mode is False but private_key was not loaded.")
        
        if self.mock_mode:
            self.private_key = type('MockKey', (), {'sign': lambda self, m, p, h: b'mock_sig'})()

        self.session = requests.Session()
        print(f"[INFO] KalshiClient initialized: mock_mode={self.mock_mode} environment={self.environment}")

    @staticmethod
    def _parse_balance_payload(data: dict) -> float | None:
        """Parse /portfolio/balance — cash available for trading, in dollars."""
        if not data:
            return None
        dollars = None
        raw_dollars = data.get("balance_dollars")
        if raw_dollars is not None and str(raw_dollars).strip() != "":
            try:
                dollars = float(raw_dollars)
            except (TypeError, ValueError):
                dollars = None
        cents = None
        raw_cents = data.get("balance", data.get("portfolio_balance"))
        if raw_cents is not None:
            try:
                cents = float(raw_cents) / 100.0
            except (TypeError, ValueError):
                cents = None
        if dollars is not None and dollars > 0:
            return dollars
        if cents is not None:
            return cents
        return dollars

    @staticmethod
    def _quote_field_to_cents(market: dict, dollars_key: str, legacy_key: str) -> int:
        """Map API dollar strings or legacy cent integers to integer cents (0–100)."""
        raw_dollars = market.get(dollars_key)
        if raw_dollars is not None and str(raw_dollars).strip() != "":
            try:
                return int(round(float(raw_dollars) * 100))
            except (TypeError, ValueError):
                pass
        legacy = market.get(legacy_key)
        if legacy is None:
            return 0
        try:
            value = float(legacy)
        except (TypeError, ValueError):
            return 0
        if 0 < value <= 1:
            return int(round(value * 100))
        return int(round(value))

    @classmethod
    def _normalize_market(cls, market: dict) -> dict:
        """Ensure legacy yes_bid/yes_ask cent fields exist for downstream NSI code."""
        out = dict(market)
        if not out.get("yes_bid"):
            bid = cls._quote_field_to_cents(out, "yes_bid_dollars", "yes_bid")
            if bid:
                out["yes_bid"] = bid
        if not out.get("yes_ask"):
            ask = cls._quote_field_to_cents(out, "yes_ask_dollars", "yes_ask")
            if ask:
                out["yes_ask"] = ask
        if not out.get("last_price"):
            last = cls._quote_field_to_cents(out, "last_price_dollars", "last_price")
            if last:
                out["last_price"] = last
        return out

    def _sign_request(self, timestamp, method, path):
        # The message is: timestamp + method + path (e.g. /trade-api/v2/portfolio/balance)
        message = f"{timestamp}{method}{path}".encode('utf-8')
        signature = self.private_key.sign(
            message,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.DIGEST_LENGTH
            ),
            hashes.SHA256()
        )
        return base64.b64encode(signature).decode('utf-8')

    def _request_with_retry(self, method, url, **kwargs):
        if self.mock_mode: return None
        
        max_retries = 3
        parsed_url = urlparse(url)
        path = parsed_url.path
        
        for attempt in range(max_retries):
            try:
                # Generate authentication headers
                timestamp = str(int(time.time() * 1000))
                signature = self._sign_request(timestamp, method, path)
                
                headers = kwargs.get("headers", {}).copy()
                headers.update({
                    "KALSHI-ACCESS-KEY": self.key_id,
                    "KALSHI-ACCESS-TIMESTAMP": timestamp,
                    "KALSHI-ACCESS-SIGNATURE": signature
                })
                
                response = self.session.request(method, url, timeout=15, **kwargs, headers=headers)
                
                # Return the response object directly
                response.raise_for_status()
                return response
            except Exception as e:
                if attempt == max_retries - 1:
                    print(f"[FATAL] Kalshi connection failed after {max_retries} attempts: {e}")
                    raise e
                wait = 2 ** attempt
                print(f"[RETRY] Kalshi connection error: {e}. Retrying in {wait}s...")
                time.sleep(wait)
        return None

    def _fetch_balance_info(self) -> dict | None:
        """Internal method to fetch the raw balance payload from Kalshi."""
        if self.mock_mode:
            return None
        try:
            res = self._request_with_retry("GET", f"{self.base_url}/portfolio/balance")
            if res and res.status_code == 200:
                return res.json()
            return None
        except Exception as e:
            print(f"[ERROR] Failed to fetch balance info: {e}")
            return None

    def get_available_cash(self) -> float | None:
        """Returns the liquid balance available for new trades in dollars (using 'balance')."""
        data = self._fetch_balance_info()
        if data:
            return self._parse_balance_payload(data)
        return None

    def get_total_portfolio_value(self) -> float | None:
        """Returns the total value of the account (positions) in dollars (using 'portfolio_value')."""
        data = self._fetch_balance_info()
        if data:
            portfolio_cents = data.get("portfolio_value", 0)
            return float(portfolio_cents) / 100.0
        return None

    def get_total_equity(self) -> float | None:
        """Returns the total account equity (cash + positions) in dollars."""
        return self.get_account_value()

    def get_account_value(self) -> float | None:
        """Returns the total account value (equity) in dollars.
        This is the sum of available cash and the value of all positions.
        """
        data = self._fetch_balance_info()
        if data:
            cash = self._parse_balance_payload(data)
            portfolio_cents = data.get("portfolio_value", 0)
            try:
                positions = float(portfolio_cents) / 100.0
            except (TypeError, ValueError):
                positions = None
            
            if cash is not None and positions is not None:
                return cash + positions
        return None

    def get_positions(self):
        if self.mock_mode: return {"market_positions": []}
        try:
            res = self._request_with_retry("GET", f"{self.base_url}/portfolio/positions")
            return res.json()
        except: return {"market_positions": []}

    def get_markets(self, limit=100):
        """Returns a list of active markets."""
        if self.mock_mode:
            return [
                {"ticker": "NBA-2026-05-18-LAL-GSW-SPREAD", "yes_bid": 0.55, "yes_ask": 0.57, "event_title": "Lakers vs Warriors Spread"},
                {"ticker": "NBA-2026-05-18-BOS-MIA-TOTAL", "yes_bid": 0.48, "yes_ask": 0.50, "event_title": "Celtics vs Heat Total Points"}
            ]
        try:
            res = self._request_with_retry("GET", f"{self.base_url}/markets", params={"limit": limit})
            if res and res.status_code == 200:
                return res.json().get("markets", [])
            return []
        except Exception as e:
            print(f"[ERROR] Failed to fetch markets: {e}")
            return []

    def get_open_nba_markets(self, limit: int = 200):
        """Open NBA markets via series_ticker=KXNBA (Kalshi sports series)."""
        if self.mock_mode:
            return [self._normalize_market(m) for m in self.get_markets()]

        nba_markers = ("KXNBA", "BSPREAD", "BGAME")
        collected: list[dict] = []
        cursor = None
        page_limit = min(max(limit, 1), 200)

        while len(collected) < limit:
            params: dict = {
                "status": "open",
                "series_ticker": "KXNBA",
                "limit": page_limit,
            }
            if cursor:
                params["cursor"] = cursor
            try:
                res = self._request_with_retry(
                    "GET", f"{self.base_url}/markets", params=params
                )
                if not res or res.status_code != 200:
                    break
                body = res.json()
                batch = body.get("markets", [])
                for market in batch:
                    ticker = market.get("ticker", "").upper()
                    if any(marker in ticker for marker in nba_markers):
                        collected.append(self._normalize_market(market))
                cursor = body.get("cursor")
                if not cursor or not batch:
                    break
            except Exception as e:
                print(f"[ERROR] Failed to fetch NBA markets: {e}")
                break

        if collected:
            return collected[:limit]

        # Fallback: scan a page of open markets if series filter returns nothing
        try:
            res = self._request_with_retry(
                "GET",
                f"{self.base_url}/markets",
                params={"status": "open", "limit": page_limit},
            )
            if res and res.status_code == 200:
                return [
                    self._normalize_market(m)
                    for m in res.json().get("markets", [])
                    if any(marker in m.get("ticker", "").upper() for marker in nba_markers)
                ][:limit]
        except Exception as e:
            print(f"[ERROR] NBA market fallback fetch failed: {e}")
        return []

    def place_order(
        self,
        ticker: str,
        *,
        side: str = "yes",
        action: str = "buy",
        count: int = 1,
        yes_price: int | None = None,
        no_price: int | None = None,
    ):
        """Place a limit order via POST /portfolio/orders (Kalshi trade API v2)."""
        if self.mock_mode:
            print(
                f"[MOCK] place_order {action} {side} count={count} "
                f"yes_price={yes_price} on {ticker}"
            )
            return {"order": {"order_id": "MOCK_ORDER_123", "status": "resting"}}

        try:
            payload: dict = {
                "ticker": ticker,
                "side": side,
                "action": action,
                "count": int(count),
                "time_in_force": "good_till_canceled",
            }
            if yes_price is not None:
                payload["yes_price"] = int(yes_price)
            if no_price is not None:
                payload["no_price"] = int(no_price)
            res = self._request_with_retry(
                "POST", f"{self.base_url}/portfolio/orders", json=payload
            )
            if res is None:
                return None
            return res.json()
        except Exception as e:
            print(f"[ERROR] Order failed: {e}")
            return None
