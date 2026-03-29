# adapters/bingx.py
import aiohttp
import hmac
import hashlib
import time
import urllib.parse
from typing import Dict, Optional, List, Any

from .base import ExchangeAdapter


class BingxAdapter(ExchangeAdapter):
    """
    Ключи через self.secrets = {"api_key": "...", "api_secret": "..."}
    Эндпоинт: /openApi/wallets/v1/capital/config/getall
    Подпись: HMAC-SHA256 по НЕотсортированной сырой query-строке (urlencode(..., safe="~")).
    """
    name = "bingx"

    BASE_URL = "https://open-api.bingx.com"
    ENDPOINT = "/openApi/wallets/v1/capital/config/getall"

    # --- утилы нормализации ---
    @staticmethod
    def _norm_net(name: str) -> str:
        if not name:
            return "All"
        n = str(name).upper()
        if "TRC" in n: return "TRC20"
        if "BEP" in n or "BSC" in n: return "BEP20"
        if "ERC" in n or "ETH" in n: return "ERC20"
        if "ARBITRUM" in n: return "Arbitrum"
        if "OPTIMISM" in n: return "Optimism"
        if "POLYGON" in n or "MATIC" in n: return "Polygon"
        if "SOL" in n: return "Solana"
        if "TON" in n: return "TON"
        return n

    @staticmethod
    def _to_bool(v) -> bool:
        if isinstance(v, bool): return v
        if isinstance(v, (int, float)): return v == 1
        if isinstance(v, str): return v.strip().lower() in ("1","true","enabled","yes","on","open")
        return False

    @staticmethod
    def _to_float(v):
        if v is None or v == "": return None
        try:
            return float(v)
        except Exception:
            return None

    @staticmethod
    def _sign_raw_query(raw_query: str, secret_key: str) -> str:
        return hmac.new(secret_key.encode(), raw_query.encode(), hashlib.sha256).hexdigest()

    def _pick(self, obj: Dict[str, Any], *keys: str):
        for k in keys:
            if k in obj:
                return obj[k]
        return None

    # --- сетевой слой ---
    async def _request(self, asset: Optional[str]) -> Optional[Dict]:
        """
        Возвращает JSON BingX или None. Подписываем *несортированную* query.
        """
        api_key = (self.secrets or {}).get("api_key")
        api_secret = (self.secrets or {}).get("api_secret")
        if not api_key or not api_secret:
            return None

        pairs = [
            ("timestamp", int(time.time() * 1000)),
            ("recvWindow", 20000),
        ]
        # Параметр "currency" у них опциональный — оставим фильтр, но даже если не сработает, ниже найдём монету в общем списке
        if asset:
            pairs.append(("currency", asset))

        qs = urllib.parse.urlencode(pairs, doseq=True, safe="~")
        signature = self._sign_raw_query(qs, api_secret)
        url = f"{self.BASE_URL}{self.ENDPOINT}?{qs}&signature={signature}"

        headers = {
            "X-BX-APIKEY": api_key,
            "User-Agent": "dw-monitor/1.0",
            "Accept": "application/json",
        }

        timeout = aiohttp.ClientTimeout(total=12)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            try:
                async with session.get(url, headers=headers) as r:
                    r.raise_for_status()
                    return await r.json()
            except Exception:
                return {"__http_error__": True, "__url__": url}

    # --- публичный интерфейс бота ---
    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        symbol = (asset_input or "").upper().strip()
        data = await self._request(symbol)
        url = f"{self.BASE_URL}{self.ENDPOINT}"

        # Больше отладочной информации в ошибках
        def _error_payload(msg: str, extra: Any = None):
            dbg = None
            if isinstance(data, dict):
                try:
                    dbg = str(data)[:500]
                except Exception:
                    dbg = None
            return {
                "deposit": "disabled",
                "withdraw": "disabled",
                "networks": [],
                "source": {"type": "api", "url": url, "error": msg, "debug": dbg or extra},
            }

        if not isinstance(data, dict) or data.get("__http_error__"):
            return _error_payload("no response or http error")

        code = str(data.get("code", ""))
        if code not in ("0", "200"):
            return _error_payload(f"bingx code={code}")

        items = data.get("data") or data.get("result") or []
        if not isinstance(items, list):
            items = [items] if items else []

        # У них монета часто называется "coin" — учитываем все варианты
        entry = None
        for it in items:
            coin = (self._pick(it, "coin", "symbol", "currency", "asset") or "").upper()
            if coin == symbol:
                entry = it
                break
        if not entry and items:
            # fallback: если сервер проигнорировал фильтр currency — пробуем найти внутри общего списка
            for it in items:
                coin = (self._pick(it, "coin", "symbol", "currency", "asset") or "").upper()
                if coin == symbol:
                    entry = it
                    break

        if not entry:
            return _error_payload("asset not found")

        # Сети: чаще всего "networkList", но подстрахуемся
        chains = entry.get("networkList") or entry.get("chains") or entry.get("networks") or []
        if not isinstance(chains, list):
            chains = [chains] if chains else []

        nets: List[Dict] = []
        for ch in chains:
            chain_name = self._pick(ch, "network", "chain", "chainName", "name", "symbol")
            # Флаги включенности
            deposit_en = self._to_bool(self._pick(ch, "depositEnable", "canDeposit", "deposit"))
            withdraw_en = self._to_bool(self._pick(ch, "withdrawEnable", "canWithdraw", "withdraw"))
            # Комиссия/минимальный депозит (если есть)
            fee = self._to_float(self._pick(ch, "withdrawFee", "fee", "withdraw_fee"))
            min_dep = self._to_float(self._pick(ch, "minDepositAmount", "minDeposit", "min_deposit"))

            nets.append({
                "name": self._norm_net(chain_name or ""),
                "deposit": "enabled" if deposit_en else "disabled",
                "withdraw": "enabled" if withdraw_en else "disabled",
                "fee": fee,
                "min": min_dep,
            })

        # Фильтр по сети, если указан
        if network:
            want = network.strip().upper()
            nets = [n for n in nets if (n.get("name") or "").upper() == want]

        dep_any = any(n["deposit"] == "enabled" for n in nets)
        wd_any = any(n["withdraw"] == "enabled" for n in nets)

        return {
            "deposit": "enabled" if dep_any else "disabled",
            "withdraw": "enabled" if wd_any else "disabled",
            "networks": nets,
            "source": {"type": "api", "url": url},
        }
