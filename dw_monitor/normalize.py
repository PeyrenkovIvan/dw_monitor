from typing import Dict, Optional

# простая мапа «биржевые коды сети -> нормализованное имя»
NETWORK_MAP = {
    "ETH": "ERC20",
    "ERC20": "ERC20",
    "TRX": "TRC20",
    "TRC20": "TRC20",
    "BSC": "BEP20",
    "BEP20": "BEP20",
    "ARBITRUM": "Arbitrum",
    "ARB": "Arbitrum",
    "MATIC": "Polygon",
    "POLYGON": "Polygon",
    "SOL": "Solana",
    "SOLANA": "Solana",
    "TON": "TON",
}

def normalize_network(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    key = name.strip().upper()
    return NETWORK_MAP.get(key, name.strip())

# приведение статусов разных форматов к «enabled/disabled»
def normalize_flag(value) -> str:
    if isinstance(value, bool):
        return "enabled" if value else "disabled"
    s = str(value).strip().lower()
    if s in {"1", "true", "yes", "on", "open", "enabled", "enable", "available"}:
        return "enabled"
    if s in {"0", "false", "no", "off", "closed", "disabled", "disable", "unavailable", "suspended", "maintenance"}:
        return "disabled"
    return "disabled"

def normalize_snapshot(raw: Dict) -> Dict:
    # ожидаем поля deposit/withdraw/networks
    deposit = normalize_flag(raw.get("deposit"))
    withdraw = normalize_flag(raw.get("withdraw"))
    nets = []
    for n in raw.get("networks", []):
        nets.append({
            "name": normalize_network(n.get("name")),
            "deposit": normalize_flag(n.get("deposit")),
            "withdraw": normalize_flag(n.get("withdraw")),
            "fee": n.get("fee"),
            "min": n.get("min"),
        })
    return {"deposit": deposit, "withdraw": withdraw, "networks": nets, "source": raw.get("source", {})}
