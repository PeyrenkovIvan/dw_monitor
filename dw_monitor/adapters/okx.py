# adapters/okx.py
import aiohttp
import base64
import hashlib
import hmac
from datetime import datetime, timezone
from typing import Dict, Optional, List
from urllib.parse import urlencode

from .base import ExchangeAdapter

OKX_BASES = [
    "https://www.okx.com",
    "https://aws.okx.com",
    "https://okx.com",
]

DEFAULT_HEADERS = {
    "Accept": "application/json",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0 Safari/537.36"
    ),
    "Referer": "https://www.okx.com/",
}

def _rfc3339_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

def _okx_sign(ts: str, method: str, path_with_query: str, body: str, secret: str) -> str:
    msg = f"{ts}{method.upper()}{path_with_query}{body or ''}"
    digest = hmac.new(secret.encode(), msg.encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()

class OkxAdapter(ExchangeAdapter):
    name = "okx"

    def _net_from_chain(self, chain: str) -> str:
        if not chain:
            return "All"
        parts = chain.split("-", 1)
        net_raw = parts[1] if len(parts) > 1 else chain
        u = net_raw.strip().upper()
        if "TRC20" in u: return "TRC20"
        if "ERC20" in u: return "ERC20"
        if "BEP20" in u or "BSC" in u: return "BEP20"
        if "ARBITRUM" in u: return "Arbitrum"
        if "POLYGON" in u or "MATIC" in u: return "Polygon"
        if "SOL" in u: return "Solana"
        if "TON" in u: return "TON"
        return net_raw.strip()

    async def _authed_get(self, session: aiohttp.ClientSession, base: str, path: str, params: dict) -> Dict:
        """
        Подписанный GET к OKX. Требует api_key, api_secret, passphrase в self.secrets.
        """
        api_key = self.secrets.get("api_key") or ""
        api_secret = self.secrets.get("api_secret") or ""
        passphrase = self.secrets.get("passphrase") or ""
        if not (api_key and api_secret and passphrase):
            raise RuntimeError("OKX credentials are missing in secrets.json")

        query = f"?{urlencode(params)}" if params else ""
        ts = _rfc3339_now()
        sign = _okx_sign(ts, "GET", f"{path}{query}", "", api_secret)

        headers = {
            **DEFAULT_HEADERS,
            "OK-ACCESS-KEY": api_key,
            "OK-ACCESS-SIGN": sign,
            "OK-ACCESS-TIMESTAMP": ts,
            "OK-ACCESS-PASSPHRASE": passphrase,
        }
        url = f"{base}{path}"
        async with session.get(url, params=params, headers=headers, timeout=aiohttp.ClientTimeout(total=12)) as r:
            r.raise_for_status()
            return await r.json()

    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        symbol = asset_input.upper()
        path = "/api/v5/asset/currencies"
        params = {"ccy": symbol}

        last_err = None
        async with aiohttp.ClientSession() as session:
            for base in OKX_BASES:
                try:
                    data = await self._authed_get(session, base, path, params)
                    if not isinstance(data, dict) or data.get("code") != "0":
                        last_err = RuntimeError(f"Bad payload from {base}: {data}")
                        continue

                    nets: List[Dict] = []
                    for item in data.get("data", []):
                        if item.get("ccy", "").upper() != symbol:
                            continue
                        name = self._net_from_chain(item.get("chain") or "")
                        dep = str(item.get("canDep", "")).lower() in ("true", "1", "yes")
                        wd  = str(item.get("canWd", "")).lower()  in ("true", "1", "yes")
                        fee = item.get("minFee") or item.get("wdFixOnChainFee") or item.get("minWdFee")
                        min_amt = item.get("minWd") or item.get("minDeposit")
                        nets.append({
                            "name": name,
                            "deposit": "enabled" if dep else "disabled",
                            "withdraw": "enabled" if wd else "disabled",
                            "fee": fee,
                            "min": min_amt,
                        })

                    if network:
                        n_up = network.strip().upper()
                        nets = [n for n in nets if (n.get("name") or "").upper() == n_up]

                    deposit_enabled  = any(n["deposit"]  == "enabled" for n in nets) if nets else False
                    withdraw_enabled = any(n["withdraw"] == "enabled" for n in nets) if nets else False

                    return {
                        "deposit": "enabled" if deposit_enabled else "disabled",
                        "withdraw": "enabled" if withdraw_enabled else "disabled",
                        "networks": nets,
                        "source": {"type": "api", "url": f"{base}{path}?{urlencode(params)}"},
                    }

                except Exception as e:
                    last_err = e
                    continue

        return {
            "deposit": "disabled",
            "withdraw": "disabled",
            "networks": [],
            "source": {"type": "api", "url": f"{OKX_BASES[0]}{path}?{urlencode(params)}", "error": str(last_err)},
        }
