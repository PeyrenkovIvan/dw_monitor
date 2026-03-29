# adapters/coinex.py  (v3: supports data.asset + data.chains)
import aiohttp
from typing import Dict, Optional, List, Any
from .base import ExchangeAdapter


class CoinexAdapter(ExchangeAdapter):
    name = "coinex"

    BASE_URL = "https://api.coinex.com"
    ENDPOINT = "/v2/assets/deposit-withdraw-config"

    # ---------- helpers ----------
    @staticmethod
    def _norm_net(name: str) -> str:
        if not name: return "All"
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
        if v in (None, ""): return None
        try: return float(v)
        except Exception: return None

    @staticmethod
    def _pick(obj: Dict[str, Any], *keys: str):
        for k in keys:
            if k in obj: return obj[k]
        return None

    @staticmethod
    def _as_ccy_str(v: Any) -> str:
        try:
            if v is None: return ""
            if isinstance(v, (str, int, float)): return str(v)
            return ""
        except Exception:
            return ""

    # ---------- http ----------
    async def _get_json(self, params: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.BASE_URL}{self.ENDPOINT}"
        timeout = aiohttp.ClientTimeout(total=12)
        async with aiohttp.ClientSession(
            timeout=timeout,
            headers={"Accept": "application/json", "User-Agent": "dw-monitor/1.0"}
        ) as session:
            async with session.get(url, params=params) as r:
                text = await r.text()
                try:
                    js = await r.json()
                except Exception:
                    js = {"__parse_error__": True}
                js["__status__"] = r.status
                js["__url__"] = str(r.url)
                js["__raw_snippet__"] = (text[:800] if text else None)
                return js

    # ---------- parsing ----------
    def _extract_nodes(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Нормализуем к списку узлов: {"ccy": "USDT", "chains": [...]}
        Поддерживаем форматы:
          A) data: {"asset": {...}, "chains": [...]}
          B) data: {"ccy": "...", "chains": [...]}
          C) data: [ {"ccy": "...", "chains":[...]}, ... ]
          D) data: {"assets":[ {...}, ... ]}
        """
        nodes: List[Dict[str, Any]] = []
        raw = data.get("data")

        # A) asset + chains
        if isinstance(raw, dict) and ("asset" in raw or "chains" in raw):
            asset = raw.get("asset") or {}
            ccy = self._as_ccy_str(self._pick(asset, "ccy", "currency", "asset"))
            chains = raw.get("chains") or []
            if not isinstance(chains, list): chains = []
            nodes.append({"ccy": ccy, "chains": chains})
            return nodes

        # B) прямой узел монеты в dict
        if isinstance(raw, dict) and ("ccy" in raw or "chains" in raw):
            ccy = self._as_ccy_str(self._pick(raw, "ccy", "currency", "asset"))
            chains = raw.get("chains") or []
            if not isinstance(chains, list): chains = []
            nodes.append({"ccy": ccy, "chains": chains})
            return nodes

        # D) assets: [...]
        if isinstance(raw, dict) and isinstance(raw.get("assets"), list):
            for it in raw["assets"]:
                if not isinstance(it, dict): continue
                ccy = self._as_ccy_str(self._pick(it, "ccy", "currency", "asset"))
                chains = it.get("chains") or []
                if not isinstance(chains, list): chains = []
                nodes.append({"ccy": ccy, "chains": chains})
            return nodes

        # C) список узлов
        if isinstance(raw, list):
            for it in raw:
                if not isinstance(it, dict): continue
                ccy = self._as_ccy_str(self._pick(it, "ccy", "currency", "asset"))
                chains = it.get("chains") or []
                if not isinstance(chains, list): chains = []
                nodes.append({"ccy": ccy, "chains": chains})

        return nodes

    # ---------- public ----------
    async def fetch_status(self, asset_input: str, network: Optional[str]) -> Dict:
        symbol_up = (asset_input or "").upper().strip()

        data = await self._get_json({"ccy": symbol_up})
        url = (data or {}).get("__url__") or f"{self.BASE_URL}{self.ENDPOINT}"

        if not isinstance(data, dict) or data.get("__status__") != 200:
            return {"deposit":"disabled","withdraw":"disabled","networks":[],
                    "source":{"type":"api","url":url,"error":f"http {data.get('__status__') if isinstance(data, dict) else 'unknown'}"}}

        if data.get("code") != 0:
            # попробуем без фильтра
            alt = await self._get_json({})
            if isinstance(alt, dict) and alt.get("code") == 0:
                data, url = alt, alt.get("__url__", url)
            else:
                return {"deposit":"disabled","withdraw":"disabled","networks":[],
                        "source":{"type":"api","url":url,"error":f"code={data.get('code')}",
                                  "debug":data.get("__raw_snippet__")}}

        nodes = self._extract_nodes(data)

        # если фильтр не сработал — ищем нужную монету
        pick = None
        for n in nodes:
            if self._as_ccy_str(n.get("ccy")).upper() == symbol_up:
                pick = n; break

        if not pick:
            # последний шанс: общий запрос и поиск
            alt = await self._get_json({})
            if isinstance(alt, dict) and alt.get("code") == 0:
                nodes = self._extract_nodes(alt)
                for n in nodes:
                    if self._as_ccy_str(n.get("ccy")).upper() == symbol_up:
                        pick = n; url = alt.get("__url__", url); break

        if not pick:
            return {"deposit":"disabled","withdraw":"disabled","networks":[],
                    "source":{"type":"api","url":url,"error":"asset not found","debug":data.get("__raw_snippet__")}}

        chains = pick.get("chains") or []
        nets: List[Dict] = []

        for ch in chains:
            if not isinstance(ch, dict): continue
            chain_name = self._pick(ch, "chain", "chain_name", "network", "name", "symbol") or ""
            deposit_en = self._to_bool(self._pick(ch, "can_deposit", "deposit_enabled", "depositEnable", "deposit"))
            withdraw_en = self._to_bool(self._pick(ch, "can_withdraw", "withdraw_enabled", "withdrawEnable", "withdraw"))
            fee = self._to_float(self._pick(ch, "withdraw_fee", "fee", "withdrawFee"))
            # у CoinEx минималка часто "min_deposit_amount"
            min_dep = self._to_float(self._pick(ch, "min_deposit_amount", "min_deposit", "minDepositAmount", "minDeposit"))

            nets.append({
                "name": self._norm_net(chain_name),
                "deposit": "enabled" if deposit_en else "disabled",
                "withdraw": "enabled" if withdraw_en else "disabled",
                "fee": fee,
                "min": min_dep,
            })

        # агрегируем общий статус (или возьми из data.asset.deposit_enabled/withdraw_enabled)
        dep_any = any(n["deposit"] == "enabled" for n in nets)
        wd_any = any(n["withdraw"] == "enabled" for n in nets)

        if network:
            want = network.strip().upper()
            nets = [n for n in nets if (n.get("name") or "").upper() == want]

        return {
            "deposit": "enabled" if dep_any else "disabled",
            "withdraw": "enabled" if wd_any else "disabled",
            "networks": nets,
            "source": {"type": "api", "url": url},
        }
