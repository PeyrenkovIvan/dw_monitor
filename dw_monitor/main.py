# main.py
import asyncio
import json
import logging
import sqlite3
import time
from datetime import datetime, timezone
from typing import Dict, Optional, List

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message, ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery,
)
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

import db
from log import setup_logging
from normalize import normalize_snapshot
from anti import AntiSpam, AntiConfig
from adapters.base import ExchangeAdapter, DummyAdapter
from adapters.gate import GateAdapter
from adapters.okx import OkxAdapter
from adapters.bybit import BybitAdapter
from adapters.kucoin import KucoinAdapter
from adapters.bitget import BitgetAdapter
from adapters.coinex import CoinexAdapter
from adapters.xt import XTAdapter
from adapters.mexc import MEXCAdapter
from adapters.bingx import BingxAdapter
from adapters.kraken import KrakenAdapter
from adapters.htx import HTXAdapter
from adapters.bitmart import BitmartAdapter
from adapters.lbank import LBankAdapter

# ---------------- CONFIG & SECRETS ----------------

def load_json(path: str) -> Dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

CFG = load_json("./config.json")
try:
    SECRETS = load_json("./secrets.json")
except FileNotFoundError:
    SECRETS = {}

alerts_logger = setup_logging(
    CFG["paths"]["log_app"],
    CFG["paths"]["log_alerts"],
    level=CFG.get("logging", {}).get("level", "INFO"),
)
db.init_db(CFG["paths"]["sqlite"])

# ---------------- BOT ----------------

bot = Bot(
    token=CFG["telegram"]["bot_token"],
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
dp = Dispatcher()

# Reply-меню
main_kb = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="➕ Трек"), KeyboardButton(text="📋 Список")]],
    resize_keyboard=True,
)

# ---------------- ADAPTER REGISTRY ----------------

async def broadcast_alert(event_id: int, text: str):
    """
    Шлём сообщение В ЛИЧКУ всем пользователям из таблицы users.
    Это тот самый «старый» маршрут, который у тебя работал.
    """
    logger = logging.getLogger("worker")

    # 1) читаем получателей из БД
    try:
        con = sqlite3.connect(CFG["paths"]["sqlite"])
        cur = con.cursor()
        rows = cur.execute("SELECT chat_id FROM users").fetchall()
        con.close()
    except Exception as e:
        logger.exception(f"[broadcast] DB read failed: {e}")
        return

    recipients = [r[0] for r in rows]
    logger.info(f"[broadcast] recipients={len(recipients)}")

    # 2) рассылаем
    for chat_id in recipients:
        try:
            await bot.send_message(chat_id, text)
            # если в твоём проекте есть лог доставки — пишем; если нет, просто пропустит
            try:
                db.log_dispatch(CFG["paths"]["sqlite"], event_id, chat_id, "ok", None)
            except Exception:
                pass
        except Exception as e:
            logger.warning(f"[broadcast] send to {chat_id} failed: {e}")
            try:
                db.log_dispatch(CFG["paths"]["sqlite"], event_id, chat_id, "error", str(e))
            except Exception:
                pass

    # 3) пишем алерт в файловый лог (если alerts_logger есть)
    try:
        alerts_logger.info(text.replace("\n", " | "))
    except Exception:
        pass

ADAPTERS: Dict[str, ExchangeAdapter] = {
    "dummy": DummyAdapter(),
    "gate":  GateAdapter(),
    "okx":   OkxAdapter(SECRETS.get("okx", {})),
    "bybit": BybitAdapter(SECRETS.get("bybit", {})),
    "kucoin": KucoinAdapter(),
    "bitget": BitgetAdapter(),
    "coinex":  CoinexAdapter(),
    "xt":     XTAdapter(),
    "mexc": MEXCAdapter(),
    "bingx":  BingxAdapter(SECRETS.get("bingx", {})),
    "kraken": KrakenAdapter(SECRETS.get("kraken", {})),
    "htx":    HTXAdapter(),
    "bitmart": BitmartAdapter(SECRETS.get("bitmart", {})),
    "lbank": LBankAdapter(SECRETS.get("lbank", {})),
}
def get_adapter(name: str) -> Optional[ExchangeAdapter]:
    return ADAPTERS.get(name)

# ---------------- ANTI-SPAM ----------------

anti = AntiSpam(AntiConfig(
    confirm_reads=CFG["polling"]["confirm_reads"],
    cooldown_sec=CFG["polling"]["cooldown_sec"],
))

# ---------------- STATE: диалог добавления трека ----------------
PENDING: Dict[int, Dict[str, str]] = {}

def parse_interval(text: str, default_sec: int) -> Optional[int]:
    t = text.strip().lower()
    try:
        if t.isdigit():            v = int(t);  return v if v > 0 else None
        if t.endswith("s"):        v = int(t[:-1]); return v if v > 0 else None
        if t.endswith("m"):        v = int(t[:-1]); return v*60 if v > 0 else None
        if t.endswith("h"):        v = int(t[:-1]); return v*3600 if v > 0 else None
    except Exception:
        return None
    return None

# ---------------- HELPERS ----------------

def human_snapshot(s: Dict) -> str:
    dep = s.get("deposit")
    wd = s.get("withdraw")
    nets = s.get("networks", [])

    def emojify(v):
        if v is None:
            return "⚪️"
        v = str(v).lower()
        if "enable" in v or v == "true":
            return "✅"
        if "disable" in v or v == "false":
            return "❌"
        return "⚪️"

    lines = []
    lines.append(f"<b>💰 Deposit:</b> {emojify(dep)} {dep}")
    lines.append(f"<b>💸 Withdraw:</b> {emojify(wd)} {wd}")

    if nets:
        lines.append("")
        lines.append("<b>🌐 Сети:</b>")
        for n in nets[:20]:
            nname = n.get("name") or "—"
            ndepo = n.get("deposit")
            nwd = n.get("withdraw")
            lines.append(
                f"• {nname} — ⬆️ {emojify(ndepo)} | ⬇️ {emojify(nwd)}"
            )
        if len(nets) > 20:
            lines.append(f"… и ещё {len(nets)-20}")

    # добавим отметку времени в конце
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines.append("")
    lines.append(f"🕓 {ts}")

    return "\n".join(lines)

# ---------------- LIST / MANAGE ----------------

def _manage_root_kb() -> InlineKeyboardMarkup:
    # добавил "Включить трек"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="▶️ Включить трек", callback_data="manage:enable")],
        [InlineKeyboardButton(text="📴 Выключить трек", callback_data="manage:disable")],
        [InlineKeyboardButton(text="❌ Удалить трек",    callback_data="manage:delete")],
    ])

def _id_choice_kb(track_ids: List[int], action: str) -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for i, tid in enumerate(track_ids, 1):
        row.append(InlineKeyboardButton(text=str(tid), callback_data=f"{action}:{tid}"))
        if i % 8 == 0:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="manage:back")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

@dp.message(F.text == "📋 Список")
async def list_tracks_cmd(m: Message):
    tracks = db.list_tracks(CFG["paths"]["sqlite"], only_enabled=False)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M %Z")
    if not tracks:
        await m.answer(f"Треков нет (на {now}).", reply_markup=main_kb)
        return
    lines = [f"{len(tracks)} трек(а) — {now}"]
    for t in tracks:
        lines.append(f"#{t.id} | {t.exchange} | {t.asset_norm} | сеть: {t.network or 'все'} | инт: {t.interval_sec}s | {'on' if t.enabled else 'off'}")
    await m.answer("\n".join(lines), reply_markup=main_kb)
    await m.answer("Выбери действие:", reply_markup=_manage_root_kb())

@dp.callback_query(F.data.startswith("manage:"))
async def manage_root(cb: CallbackQuery):
    action = cb.data.split(":")[1]
    if action == "back":
        await cb.message.edit_text("Выбери действие:", reply_markup=_manage_root_kb())
        await cb.answer()
        return

    tracks = db.list_tracks(CFG["paths"]["sqlite"], only_enabled=False)
    if not tracks:
        await cb.answer("Нет треков");  return

    ids_all = [t.id for t in tracks]
    ids_enabled  = [t.id for t in tracks if t.enabled]
    ids_disabled = [t.id for t in tracks if not t.enabled]

    if action == "enable":
        if not ids_disabled:
            await cb.answer("Выключенных треков нет"); return
        kb = _id_choice_kb(ids_disabled, "enable")
        await cb.message.edit_text("Включить какой трек?", reply_markup=kb)
        await cb.answer(); return

    if action == "disable":
        if not ids_enabled:
            await cb.answer("Все треки уже выключены"); return
        kb = _id_choice_kb(ids_enabled, "disable")
        await cb.message.edit_text("Выключить какой трек?", reply_markup=kb)
        await cb.answer(); return

    if action == "delete":
        kb = _id_choice_kb(ids_all, "delete")
        await cb.message.edit_text("Удалить какой трек?", reply_markup=kb)
        await cb.answer(); return

@dp.callback_query(F.data.startswith("enable:"))
async def enable_track_cb(cb: CallbackQuery):
    _, tid = cb.data.split(":")
    tid = int(tid)
    db.enable_track(CFG["paths"]["sqlite"], tid, True)
    # подстрахуем планировщик — пусть проверит сразу
    _next_run_at[tid] = 0.0
    await cb.message.edit_text(f"Трек #{tid} включён.")
    await cb.answer()

@dp.callback_query(F.data.startswith("disable:"))
async def disable_track_cb(cb: CallbackQuery):
    _, tid = cb.data.split(":")
    tid = int(tid)
    db.enable_track(CFG["paths"]["sqlite"], tid, False)
    anti.reset_for_track(tid)
    await cb.message.edit_text(f"Трек #{tid} выключён.")
    await cb.answer()

@dp.callback_query(F.data.startswith("delete:"))
async def delete_track_cb(cb: CallbackQuery):
    _, tid = cb.data.split(":")
    tid = int(tid)
    db.delete_track(CFG["paths"]["sqlite"], tid)
    anti.reset_for_track(tid)
    await cb.message.edit_text(f"Трек #{tid} удалён.")
    await cb.answer()

# ---------------- ADD TRACK FLOW ----------------

@dp.message(Command("start"))
async def cmd_start(m: Message):
    db.add_user(CFG["paths"]["sqlite"], m.chat.id)
    await m.answer(
        "Привет! Ты подписан на алерты по статусам депозитов/выводов.\n"
        "Нажми «➕ Трек», чтобы добавить наблюдение.",
        reply_markup=main_kb,
    )

@dp.message(F.text == "➕ Трек")
async def add_track_start(m: Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Gate", callback_data="pickex:gate"),
         InlineKeyboardButton(text="OKX",  callback_data="pickex:okx")],
         [InlineKeyboardButton(text="Bybit", callback_data="pickex:bybit"),
         InlineKeyboardButton(text="KuCoin", callback_data="pickex:kucoin")],
         [InlineKeyboardButton(text="Bitget",  callback_data="pickex:bitget"),
         InlineKeyboardButton(text="CoinEx",  callback_data="pickex:coinex")],
         [InlineKeyboardButton(text="XT.com", callback_data="pickex:xt"),
         InlineKeyboardButton(text="MEXC", callback_data="pickex:mexc")],
         [InlineKeyboardButton(text="BingX", callback_data="pickex:bingx"),
         InlineKeyboardButton(text="Kraken", callback_data="pickex:kraken")],
         [InlineKeyboardButton(text="HTX", callback_data="pickex:htx"),
         InlineKeyboardButton(text="BitMart", callback_data="pickex:bitmart")],
         [InlineKeyboardButton(text="LBank", callback_data="pickex:lbank")],
        # [InlineKeyboardButton(text="Dummy", callback_data="pickex:dummy")],
    ])
    PENDING[m.from_user.id] = {"stage": "exchange"}
    await m.answer("Выбери биржу:", reply_markup=kb)

@dp.callback_query(F.data.startswith("pickex:"))
async def pick_exchange(cb: CallbackQuery):
    exchange = cb.data.split(":")[1]
    PENDING[cb.from_user.id] = {"stage": "asset", "exchange": exchange}
    await cb.message.answer(
        f"Биржа: <b>{exchange}</b>\nВведи тикер или контракт (например: <code>USDT</code> или <code>0x...</code>):"
    )
    await cb.answer()

@dp.message()
async def handle_dialog(m: Message):
    st = PENDING.get(m.from_user.id)
    if not st:
        return
    if st.get("stage") == "asset":
        asset_input = m.text.strip()
        asset_norm = asset_input.upper() if not asset_input.startswith("0x") else asset_input
        PENDING[m.from_user.id].update({"stage": "interval", "asset_input": asset_input, "asset_norm": asset_norm})
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="⏱ 30s",  callback_data="pickint:30"),
            InlineKeyboardButton(text="⏱ 60s",  callback_data="pickint:60"),
            InlineKeyboardButton(text="⏱ 120s", callback_data="pickint:120"),
            InlineKeyboardButton(text="⏱ 300s", callback_data="pickint:300"),
        ]])
        await m.answer(
            "Через какой интервал опрашивать?\n"
            "Можно нажать кнопку или ввести вручную (например: <code>45</code>, <code>90s</code>, <code>2m</code>, <code>1h</code>).",
            reply_markup=kb
        )
        return
    if st.get("stage") == "interval":
        interval = parse_interval(m.text, CFG["polling"]["default_interval_sec"])
        if interval is None:
            await m.answer("Не понял интервал. Введи, например: 45, 90s, 2m, 1h")
            return
        await _finalize_track(m, interval)
        return

async def _finalize_track(m: Message, interval_sec: int):
    st = PENDING.get(m.from_user.id)
    if not st or st.get("stage") != "interval":
        return
    track_id = db.add_track(
        CFG["paths"]["sqlite"], st["exchange"], st["asset_input"], st["asset_norm"], None, int(interval_sec)
    )
    PENDING.pop(m.from_user.id, None)
    await m.answer(
        f"Трек создан: #{track_id} — {st['exchange']} / {st['asset_norm']} / сети: все.\n"
        f"Интервал: {interval_sec}s",
        reply_markup=main_kb,
    )

@dp.callback_query(F.data.startswith("pickint:"))
async def pick_interval(cb: CallbackQuery):
    st = PENDING.get(cb.from_user.id)
    if not st or st.get("stage") != "interval":
        await cb.answer();  return
    _, sec = cb.data.split(":")
    class _DummyMsg:
        def __init__(self, chat_id, user_id):
            self.chat = type("C", (), {"id": chat_id})
            self.from_user = type("U", (), {"id": user_id})
        async def answer(self, *args, **kwargs):
            await bot.send_message(self.chat.id, *args, **kwargs)
    await _finalize_track(_DummyMsg(cb.message.chat.id, cb.from_user.id), int(sec))
    await cb.answer()

# ---------------- WORKER / SCHEDULER ----------------

_next_run_at: Dict[int, float] = {}
def _due(track_id: int) -> bool: return time.time() >= _next_run_at.get(track_id, 0.0)
def _schedule_next(track_id: int, interval_sec: int): _next_run_at[track_id] = time.time() + max(1, interval_sec)

async def poll_once(track, logger):
    adapter = get_adapter(track.exchange)
    if not adapter:
        logger.warning(f"No adapter for {track.exchange}")
        return
    try:
        raw = await adapter.fetch_status(track.asset_input, track.network)
        new_snap = normalize_snapshot(raw)
    except NotImplementedError:
        logger.info(f"Adapter {track.exchange} not implemented yet.")
        return
    except Exception as e:
        logger.exception(f"fetch_status error for track #{track.id}: {e}")
        return

    last_snap = db.get_snapshot(CFG["paths"]["sqlite"], track.id)

    if last_snap is None:
        db.set_snapshot(CFG["paths"]["sqlite"], track.id, new_snap)
        logging.getLogger("worker").info(f"[{track.id}] INIT snapshot saved; alert_on_init={CFG.get('testing', {}).get('alert_on_init', False)}")
        if CFG.get("testing", {}).get("alert_on_init", False):
            event_id = db.add_event(
                CFG["paths"]["sqlite"], track.id, "init_snapshot", {},
                new_snap, new_snap.get("source", {}).get("type", "unknown"),
            )
            text = (
                f"🟢 <b>Стартовый снимок</b>\n\n"
                f"<b>Биржа:</b> {track.exchange.upper()}\n"
                f"<b>Актив:</b> {track.asset_norm}\n\n"
                f"{human_snapshot(new_snap)}"
            )
            try:
                await broadcast_alert(event_id, text)  # твой текущий маршрут отправки
                logging.getLogger("worker").info(f"[{track.id}] INIT alert sent via broadcast_alert()")
            except Exception as e:
                logging.getLogger("worker").exception(f"[{track.id}] INIT send failed: {e}")
        else:
            logging.getLogger("worker").info(f"[{track.id}] INIT suppressed (alert_on_init=false)")
        return

    delta = (json.dumps(new_snap, sort_keys=True) != json.dumps(last_snap, sort_keys=True))
    if not delta:
        logging.getLogger("worker").debug(f"Track #{track.id} no change.")
        return

    immediate = CFG.get("testing", {}).get("alert_immediate", False)
    ok_to_alert = immediate or anti.should_alert(track.id, new_snap, last_snap)

    if ok_to_alert:
        event_type = "status_changed" if not immediate else "status_changed_immediate"
        event_id = db.add_event(
            CFG["paths"]["sqlite"], track.id, event_type, last_snap, new_snap,
            new_snap.get("source", {}).get("type", "unknown"),
        )
        now_utc = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S %Z')
        text = (
            f"🔔 <b>Смена статуса</b>{' (имм.)' if immediate else ''}\n\n"
            f"<b>Биржа:</b> {track.exchange.upper()}\n"
            f"<b>Актив:</b> {track.asset_norm}\n\n"
            f"{human_snapshot(new_snap)}"
        )
        await broadcast_alert(event_id, text)
        db.set_snapshot(CFG["paths"]["sqlite"], track.id, new_snap)
    else:
        logging.getLogger("worker").debug(f"Track #{track.id} change seen, waiting for confirm/cooldown.")

async def worker_loop():
    logger = logging.getLogger("worker"); logger.info("Worker started")
    while True:
        tracks = db.list_tracks(CFG["paths"]["sqlite"], only_enabled=True)
        now = time.time()
        if not tracks:
            await asyncio.sleep(1.0); continue
        for t in tracks:
            _next_run_at.setdefault(t.id, 0.0)
        any_polled = False
        for t in tracks:
            if not _due(t.id): continue
            await poll_once(t, logger)
            _schedule_next(t.id, t.interval_sec)
            any_polled = True
            await asyncio.sleep(0.05)
        if not any_polled:
            sleep_for = min(max(_next_run_at.values()) - now, 1.0)
            await asyncio.sleep(max(0.05, sleep_for))

# ---------------- MAIN ----------------

async def main():
    worker_task = asyncio.create_task(worker_loop())
    await dp.start_polling(bot)
    await worker_task

if __name__ == "__main__":
    asyncio.run(main())
