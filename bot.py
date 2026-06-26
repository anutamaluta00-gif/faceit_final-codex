from dotenv import load_dotenv
load_dotenv()
import os
import re as _re
import asyncio
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters, JobQueue
)
from faceit_api import FaceitAPI
from storage import Storage

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "8995339085:AAEZuVhvS092HRr9CNsvUCdWDGJFNE4gcS0")
FACEIT_API_KEY = os.getenv("FACEIT_API_KEY", "197f53e5-dc53-4f81-9a62-217d2e0417a3")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data.json")

storage = Storage(DATA_FILE)
faceit  = FaceitAPI(FACEIT_API_KEY)

CS2_MAPS = [
    "de_ancient", "de_anubis", "de_dust2", "de_inferno",
    "de_mirage", "de_nuke", "de_overpass", "de_vertigo", "de_train"
]
MAP_NAMES = {
    "de_ancient":  "Ancient",  "de_anubis":   "Anubis",
    "de_dust2":    "Dust2",    "de_inferno":  "Inferno",
    "de_mirage":   "Mirage",   "de_nuke":     "Nuke",
    "de_overpass": "Overpass", "de_vertigo":  "Vertigo",
    "de_train":    "Train",
}

# ─── Reply-keyboard кнопки ─────────────────────────────────
MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["🎮 Match", "📊 Stats"],
        ["🗺 Карты", "📋 Список"],
        ["🔄 Обновить", "👥 Друзья"]
    ],
    resize_keyboard=True,
    one_time_keyboard=False,
)


# ─── Утилиты ───────────────────────────────────────────────

def get_level_emoji(level: int) -> str:
    emojis = {1:"⬜",2:"🟩",3:"🟩",4:"🟨",5:"🟨",
               6:"🟧",7:"🟧",8:"🟥",9:"🟥",10:"🟪"}
    return emojis.get(level, "⬜")


def sf(val, default=0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def normalize_nickname(raw: str) -> str:
    return raw.rstrip("/").split("/")[-1] if "faceit.com" in raw else raw


def extract_match_id(raw: str) -> str | None:
    m = _re.search(r"room/([a-f0-9\-]{36,})", raw)
    if m:
        return m.group(1)
    if _re.fullmatch(r"[a-f0-9\-]{36,}", raw):
        return raw
    return None


def period_label(period: str) -> str:
    return {"7": "7 дней", "30": "30 дней", "all": "всё время", "last5": "последние 5 матчей"}.get(period, period)


def calculate_score(player: dict) -> float:
    stats = player.get("stats", {})
    score = (
        sf(player.get("elo", 0)) * 0.4 +
        sf(stats.get("Average K/D Ratio")) * 200 +
        sf(stats.get("Win Rate %")) * 3 +
        sf(stats.get("Average Headshots %")) * 1.5 +
        sf(stats.get("Average K/R Ratio")) * 100
    )
    return round(score, 1)


# ─── Форматирование ────────────────────────────────────────

def format_player_stats(player: dict) -> str:
    stats   = player.get("stats", {})
    level   = player.get("level", 1)
    elo     = player.get("elo", 0)
    emoji   = get_level_emoji(level)
    kd      = sf(stats.get("Average K/D Ratio"))
    kr      = sf(stats.get("Average K/R Ratio"))
    wr      = sf(stats.get("Win Rate %"))
    hs      = sf(stats.get("Average Headshots %"))
    matches = stats.get("Matches", "0")
    return (
        f"{emoji} *{player['nickname']}* — Lvl {level} ({elo} ELO)\n"
        f"  🎯 K/D: `{kd:.2f}` | K/R: `{kr:.2f}`\n"
        f"  💀 HS: `{hs:.0f}%` | WR: `{wr:.0f}%`\n"
        f"  🎮 Матчей: `{matches}`"
    )


def format_period_stats(player: dict, period: str) -> str:
    stats     = player.get("stats", {})
    kd        = sf(stats.get("Average K/D Ratio"))
    kr        = sf(stats.get("Average K/R Ratio"))
    wr        = sf(stats.get("Win Rate %"))
    hs        = sf(stats.get("Average Headshots %"))
    matches   = int(sf(stats.get("Matches", 0)))
    kills     = int(sf(stats.get("Kills", 0)))
    deaths    = int(sf(stats.get("Deaths", 0)))
    headshots = int(sf(stats.get("Headshots", 0)))

    text = (
        f"📊 *{player['nickname']}* — *{period_label(period)}*\n"
        f"Lvl {player.get('level','?')} | {player.get('elo','?')} ELO\n\n"
        f"🎮 Матчей: `{matches}`\n"
        f"🏆 WR: `{wr:.0f}%`\n"
        f"🎯 K/D: `{kd:.2f}` | K/R: `{kr:.2f}`\n"
        f"💀 HS: `{hs:.0f}%`"
    )
    if period != "all":
        text += (
            f"\n\n🔫 Kills: `{kills}` | Deaths: `{deaths}`"
            f"\n🎯 Headshots: `{headshots}`"
        )
        if matches == 0:
            text += "\n\nНет найденных матчей за этот период."
    return text


def format_last5_stats(player: dict) -> str:
    stats     = player.get("stats", {})
    kd        = sf(stats.get("Average K/D Ratio"))
    kr        = sf(stats.get("Average K/R Ratio"))
    wr        = sf(stats.get("Win Rate %"))
    hs        = sf(stats.get("Average Headshots %"))
    matches   = int(sf(stats.get("Matches", 0)))
    kills     = int(sf(stats.get("Kills", 0)))
    deaths    = int(sf(stats.get("Deaths", 0)))
    results   = stats.get("match_results", [])

    text = (
        f"🕐 *{player['nickname']}* — *последние {matches} матчей*\n"
        f"Lvl {player.get('level','?')} | {player.get('elo','?')} ELO\n\n"
        f"🏆 WR: `{wr:.0f}%`\n"
        f"🎯 K/D: `{kd:.2f}` | K/R: `{kr:.2f}`\n"
        f"💀 HS: `{hs:.0f}%`\n"
        f"🔫 Kills: `{kills}` | Deaths: `{deaths}`"
    )

    if results:
        text += "\n\n📋 *Разбивка по матчам:*\n"
        for r in results:
            icon  = "✅" if r.get("won") else "❌"
            score = r.get("score", "")
            score_str = f" `{score}`" if score else ""
            text += (
                f"{icon} *{r.get('map','?')}*{score_str} — "
                f"K/D:`{r['k']}/{r['d']}` ({r['kd']:.2f}) HS:`{r['hs']}`\n"
            )

    return text


def build_stats_keyboard(nickname: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("7д",   callback_data=f"stats:7:{nickname}"),
            InlineKeyboardButton("30д",  callback_data=f"stats:30:{nickname}"),
            InlineKeyboardButton("∞",    callback_data=f"stats:all:{nickname}"),
            InlineKeyboardButton("🕐 5М", callback_data=f"stats:last5:{nickname}"),
        ],
        [
            InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu"),
        ],
    ])


# ─── /maps ──────────────────────

def build_maps_text(players: list) -> str:
    text = "🗺 *Винрейт по картам*\n\n"
    found_any = False

    for map_key in CS2_MAPS:
        map_name = MAP_NAMES.get(map_key, map_key)
        entries = []
        for player in players:
            map_data = player.get("map_stats", {}).get(map_key, {})
            matches = sf(map_data.get("Matches", "0"))
            if matches < 1:
                continue
            entries.append((
                player["nickname"],
                sf(map_data.get("Win Rate %")),
                sf(map_data.get("Average K/D Ratio")),
                sf(map_data.get("Average K/R Ratio")),
                int(matches),
            ))

        if not entries:
            continue

        found_any = True
        entries.sort(key=lambda x: x[1], reverse=True)
        medals = ["🥇", "🥈", "🥉"]
        text += f"📍 *{map_name}*\n"
        for i, (nick, wr, kd, kr, m) in enumerate(entries):
            medal = medals[i] if i < 3 else "▪️"
            text += f"  {medal} *{nick}* — WR:`{wr:.0f}%` K/D:`{kd:.2f}` `({m}м)`\n"
        text += "\n"

    if not found_any:
        text += (
            "❌ Данных по картам нет.\n\n"
            "Попробуй:\n"
            "1. `/refresh` — обновить статистику\n"
            "2. Убедись что у игроков есть матчи на FACEIT CS2"
        )
    return text


# ─── Match Analysis ────────────────────────────────────────

def format_match_player_line(p: dict) -> str:
    stats = p.get("stats", {})
    kd    = sf(stats.get("Average K/D Ratio"))
    wr    = sf(stats.get("Win Rate %"))
    hs    = sf(stats.get("Average Headshots %"))
    elo   = p.get("elo", "?")
    lvl   = p.get("level", "?")
    emoji = get_level_emoji(int(lvl) if str(lvl).isdigit() else 1)
    return (
        f"{emoji} *{p['nickname']}* Lvl{lvl} ({elo} ELO)\n"
        f"   K/D:`{kd:.2f}` HS:`{hs:.0f}%` WR:`{wr:.0f}%`"
    )


def build_match_compare_text(match_info: dict, team1_players: list, team2_players: list) -> str:
    t1_name   = match_info.get("team1_name", "Команда 1")
    t2_name   = match_info.get("team2_name", "Команда 2")
    status    = match_info.get("status", "")
    voted_map = match_info.get("voting_map", "")

    def avg_stat(players, key):
        vals = [sf(p.get("stats", {}).get(key, 0)) for p in players]
        return sum(vals) / len(vals) if vals else 0.0

    def avg_elo(players):
        elos = [sf(p.get("elo", 0)) for p in players]
        return sum(elos) / len(elos) if elos else 0.0

    text = "⚔️ *Анализ матча*\n"
    if status:
        text += f"Статус: `{status}`\n"
    if voted_map:
        text += f"🗺 Карта: `{voted_map}`\n"
    text += "\n"

    text += f"🔵 *{t1_name}*\n"
    for p in team1_players:
        text += format_match_player_line(p) + "\n"
    a1_elo = avg_elo(team1_players)
    a1_kd  = avg_stat(team1_players, "Average K/D Ratio")
    text += f"  📊 Ср. ELO:`{a1_elo:.0f}` | Ср. K/D:`{a1_kd:.2f}`\n\n"

    text += f"🔴 *{t2_name}*\n"
    for p in team2_players:
        text += format_match_player_line(p) + "\n"
    a2_elo = avg_elo(team2_players)
    a2_kd  = avg_stat(team2_players, "Average K/D Ratio")
    text += f"  📊 Ср. ELO:`{a2_elo:.0f}` | Ср. K/D:`{a2_kd:.2f}`\n\n"

    text += "━━━━━━━━━━━━━━━━━━━\n"
    text += "📈 *Сравнение команд*\n"

    def vs(label, v1, v2, fmt=".0f"):
        w1 = "✅" if v1 >= v2 else "❌"
        w2 = "✅" if v2 > v1  else "❌"
        return f"{label}: {w1}`{v1:{fmt}}` vs `{v2:{fmt}}`{w2}\n"

    text += vs("ELO", a1_elo, a2_elo)
    text += vs("K/D", a1_kd,  a2_kd, ".2f")
    text += vs("HS%", avg_stat(team1_players, "Average Headshots %"),
                      avg_stat(team2_players, "Average Headshots %"))
    text += vs("WR%", avg_stat(team1_players, "Win Rate %"),
                      avg_stat(team2_players, "Win Rate %"))

    fav = t1_name if a1_elo >= a2_elo else t2_name
    text += f"\n🏆 Фаворит по ELO: *{fav}*"
    return text


def build_match_maps_text(team1_players: list, team2_players: list,
                           t1_name: str, t2_name: str) -> str:
    text = "🗺 *Статистика по картам*\n\n"
    found_any = False

    for map_key in CS2_MAPS:
        map_name = MAP_NAMES.get(map_key, map_key)

        def team_avg(players, stat_key, mk=map_key):
            vals = []
            for p in players:
                md = p.get("map_stats", {}).get(mk, {})
                if sf(md.get("Matches", 0)) >= 1:
                    vals.append(sf(md.get(stat_key, 0)))
            return sum(vals) / len(vals) if vals else None

        def team_matches(players, mk=map_key):
            total = 0
            for p in players:
                md = p.get("map_stats", {}).get(mk, {})
                total += int(sf(md.get("Matches", 0)))
            return total

        wr1 = team_avg(team1_players, "Win Rate %")
        wr2 = team_avg(team2_players, "Win Rate %")
        kd1 = team_avg(team1_players, "Average K/D Ratio")
        kd2 = team_avg(team2_players, "Average K/D Ratio")
        m1  = team_matches(team1_players)
        m2  = team_matches(team2_players)

        if wr1 is None and wr2 is None:
            continue

        found_any = True
        text += f"📍 *{map_name}*\n"

        def fmt_team(name, wr, kd, m):
            if wr is None:
                return f"  • *{name}*: нет данных\n"
            return f"  • *{name}*: WR:`{wr:.0f}%` K/D:`{kd:.2f}` `({m}м)`\n"

        text += fmt_team(t1_name, wr1, kd1, m1)
        text += fmt_team(t2_name, wr2, kd2, m2)

        if wr1 is not None and wr2 is not None:
            if wr1 == wr2:
                text += f"  🤝 Равно по WR\n"
            else:
                adv = t1_name if wr1 > wr2 else t2_name
                text += f"  🏆 Лучше: *{adv}*\n"
        text += "\n"

    if not found_any:
        text += "❌ Нет данных по картам для игроков этого матча."
    return text


def build_match_ingame_text(match_info: dict, ingame: dict,
                             team1_ids: list, team2_ids: list) -> str:
    t1_name = match_info.get("team1_name", "Команда 1")
    t2_name = match_info.get("team2_name", "Команда 2")
    voted_map = match_info.get("voting_map", "")

    def fmt_player(pid):
        p = ingame.get(pid, {})
        if not p:
            return ""
        won   = p.get("result", "0") in ("1", "win", "won", "true")
        kills = int(p.get("kills", 0))
        deaths= int(p.get("deaths", 0))
        hs    = int(p.get("hs", 0))
        mvps  = int(p.get("mvps", 0))
        kd    = p.get("kd", 0.0)
        nick  = p.get("nickname", pid)
        return (
            f"  {'✅' if won else '❌'} *{nick}*\n"
            f"   K/D:`{kills}/{deaths}` ({kd:.2f}) HS:`{hs}` MVP:`{mvps}`\n"
        )

    text = "🎮 *Статистика матча*\n"
    if voted_map:
        text += f"🗺 Карта: `{voted_map}`\n"
    text += "\n"

    text += f"🔵 *{t1_name}*\n"
    for pid in team1_ids:
        text += fmt_player(pid)

    text += f"\n🔴 *{t2_name}*\n"
    for pid in team2_ids:
        text += fmt_player(pid)

    return text


# ─── Загрузка данных ───────────────────────────────────────

async def load_player_for_compare(nickname: str) -> dict | None:
    player_data = await faceit.get_player(nickname)
    if not player_data:
        return None
    pid = player_data["player_id"]
    player_data["stats"]     = await faceit.get_player_stats(pid) or {}
    player_data["map_stats"] = await faceit.get_map_stats(pid) or {}
    player_data["score"]     = calculate_score(player_data)
    return player_data


async def load_player_stats_for_period(nickname: str, period: str) -> dict | None:
    player_data = await faceit.get_player(nickname)
    if not player_data:
        return None
    pid = player_data["player_id"]
    if period == "all":
        player_data["stats"] = await faceit.get_player_stats(pid) or {}
    elif period == "last5":
        player_data["stats"] = await faceit.get_player_last_n_stats(pid, 5) or {}
    else:
        player_data["stats"] = await faceit.get_player_period_stats(pid, int(period)) or {}
    return player_data


def build_two_players_compare(p1: dict, p2: dict) -> str:
    s1, s2 = p1.get("stats", {}), p2.get("stats", {})

    def cmp_line(label, v1, v2, fmt=".2f"):
        f1, f2 = sf(v1), sf(v2)
        left  = "✅" if f1 >= f2 else "❌"
        right = "✅" if f2 > f1  else "❌"
        return f"{label}: {left} `{f1:{fmt}}` vs `{f2:{fmt}}` {right}\n"

    score1 = sf(p1.get("score", 0))
    score2 = sf(p2.get("score", 0))
    winner = p1["nickname"] if score1 >= score2 else p2["nickname"]

    text = (
        f"📊 *Сравнение игроков*\n\n"
        f"{format_player_stats(p1)}\n  🏅 Счёт: *{score1:.1f}*\n\n"
        f"{format_player_stats(p2)}\n  🏅 Счёт: *{score2:.1f}*\n\n"
        f"━━━━━━━━━━━━━━━━━━━\n"
        f"📈 *{p1['nickname']}* vs *{p2['nickname']}*\n"
    )
    text += cmp_line("ELO", p1.get("elo", 0), p2.get("elo", 0), ".0f")
    text += cmp_line("K/D", s1.get("Average K/D Ratio", 0), s2.get("Average K/D Ratio", 0))
    text += cmp_line("K/R", s1.get("Average K/R Ratio", 0), s2.get("Average K/R Ratio", 0))
    text += cmp_line("HS%", s1.get("Average Headshots %", 0), s2.get("Average Headshots %", 0), ".0f")
    text += cmp_line("WR%", s1.get("Win Rate %", 0), s2.get("Win Rate %", 0), ".0f")
    text += f"\n🏆 Лучше по общему счёту: *{winner}*"
    return text


# ─── Авто-обновление (раз в сутки) ────────────────────────

async def auto_refresh_job(context: ContextTypes.DEFAULT_TYPE):
    all_chats = storage.get_all_chats()
    for chat_id in all_chats:
        players = storage.get_players(chat_id)
        if not players:
            continue

        changes = []
        for player in players:
            try:
                old_elo = sf(player.get("elo", 0))
                fresh = await faceit.get_player(player["nickname"])
                if not fresh:
                    continue
                pid = fresh["player_id"]
                fresh["stats"]     = await faceit.get_player_stats(pid) or {}
                fresh["map_stats"] = await faceit.get_map_stats(pid) or {}
                fresh["score"]     = calculate_score(fresh)
                fresh["added_at"]  = player.get("added_at", datetime.now().isoformat())
                storage.update_player(chat_id, fresh)

                new_elo = sf(fresh.get("elo", 0))
                diff = int(new_elo - old_elo)
                if diff != 0:
                    arrow = "📈" if diff > 0 else "📉"
                    sign  = "+" if diff > 0 else ""
                    changes.append(f"{arrow} *{fresh['nickname']}*: {sign}{diff} ELO ({int(new_elo)})")
            except Exception as e:
                logger.error(f"Auto-refresh error for {player.get('nickname')}: {e}")

        storage.set_last_update(chat_id, datetime.now().strftime("%d.%m.%Y %H:%M"))

        if changes:
            text = "🔔 *Авто-обновление ELO*\n\n" + "\n".join(changes)
            try:
                await context.bot.send_message(chat_id=int(chat_id), text=text, parse_mode="Markdown")
            except Exception as e:
                logger.error(f"Failed to notify {chat_id}: {e}")


# ─── Отслеживание друзей (каждые 3 минуты) ────────────────

async def friends_status_job(context: ContextTypes.DEFAULT_TYPE):
    all_chats = storage.get_all_chats()
    for chat_id in all_chats:
        friends = storage.get_friends(chat_id)
        if not friends:
            continue

        for friend in friends:
            try:
                active_match = await faceit.get_player_active_match(friend["player_id"])
                current_status = "in_match" if active_match else "offline"
                old_status = friend.get("status", "offline")

                if current_status == old_status:
                    await asyncio.sleep(0.3)
                    continue

                match_id = active_match.get("match_id") if active_match else None
                storage.update_friend_match(chat_id, friend["player_id"], current_status, match_id)

                # Не отправляем уведомление если выключено для этого друга
                if not friend.get("notifications", True):
                    await asyncio.sleep(0.3)
                    continue

                if current_status == "in_match":
                    # Определяем карту если уже проголосовали
                    voted_map = ""
                    voting = active_match.get("voting", {})
                    if voting:
                        picked = voting.get("map", {}).get("pick", [])
                        if picked:
                            voted_map = f"\n🗺 Карта: *{MAP_NAMES.get(picked[-1], picked[-1])}*"

                    status_label = active_match.get("status", "").upper()
                    phase = {
                        "CONFIGURING": "настройка лобби",
                        "VOTING":      "голосование за карту",
                        "READY":       "все готовы",
                        "CHECK_IN":    "чек-ин",
                        "ONGOING":     "идёт игра",
                    }.get(status_label, "матч найден")

                    match_url = f"https://www.faceit.com/en/cs2/room/{match_id}"
                    text = (
                        f"🟢 *{friend['nickname']}* вошёл в матч!\n"
                        f"📍 Фаза: {phase}{voted_map}\n\n"
                        f"🔗 [Смотреть матч]({match_url})"
                    )

                elif current_status == "offline":
                    # Матч закончился — пробуем получить результат
                    last_mid = friend.get("last_match_id")
                    result_text = ""
                    if last_mid:
                        try:
                            ms = await faceit.get_match_stats(last_mid)
                            ps = faceit._find_player_match_stats(ms, friend["player_id"])
                            if ps:
                                won  = str(ps.get("Result", "0")).lower() in ("1", "win", "won", "true")
                                k    = int(faceit._to_float(ps.get("Kills", 0)))
                                d    = int(faceit._to_float(ps.get("Deaths", 0)))
                                hs   = int(faceit._to_float(ps.get("Headshots", 0)))
                                kd   = round(k / d, 2) if d > 0 else float(k)
                                rs   = ps.get("_round_stats", {})
                                score = rs.get("Score", "")
                                map_n = MAP_NAMES.get(rs.get("Map", ""), rs.get("Map", ""))
                                outcome = "✅ Победа" if won else "❌ Поражение"
                                result_text = (
                                    f"\n\n{outcome} · {map_n} `{score}`"
                                    f"\nK/D: `{k}/{d}` ({kd:.2f}) HS: `{hs}`"
                                )
                        except Exception as e:
                            logger.error(f"Result fetch error: {e}")

                    text = f"🔴 *{friend['nickname']}* закончил матч{result_text}"

                await context.bot.send_message(
                    chat_id=int(chat_id),
                    text=text,
                    parse_mode="Markdown",
                    disable_web_page_preview=True
                )
                await asyncio.sleep(0.3)

            except Exception as e:
                logger.error(f"Friend status check error for {friend.get('nickname')}: {e}")


# ─── Handlers ──────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("waiting", None)
    text = (
        "👋 *FACEIT Stats Bot*\n\n"
        "Сравниваю статистику CS2 игроков на FACEIT и слежу за друзьями!\n\n"
        "📌 *Основные команды:*\n"
        "/add `<ник или ссылка>` — добавить игрока в статистику\n"
        "/list — список игроков\n"
        "/stats `<ник>` — статистика за 7/30 дней, всё время или последние 5 матчей\n"
        "/compare — рейтинг + сравнение\n"
        "/maps — винрейт по картам\n"
        "/match `<ссылка>` — анализ матча FACEIT\n"
        "/refresh — обновить статистику\n"
        "/remove `<ник>` — удалить из статистики\n\n"
        "👥 *Команды для друзей:*\n"
        "/addfriend `<ник>` — добавить друга\n"
        "/friends — список друзей\n"
        "/removefriend `<ник>` — удалить друга\n\n"
        "🔔 Бот присылает уведомление, когда друг начинает матч (проверка каждые 3 минуты)."
    )
    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=MAIN_KEYBOARD)


async def add_player(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    if not context.args:
        await update.message.reply_text("❌ Укажи ник!\nПример: `/add s1mple`", parse_mode="Markdown")
        return

    raw      = context.args[0]
    nickname = normalize_nickname(raw)
    msg = await update.message.reply_text(f"🔍 Ищу *{nickname}*...", parse_mode="Markdown")

    player_data = await faceit.get_player(nickname)
    if not player_data:
        await msg.edit_text(f"❌ Игрок *{nickname}* не найден на FACEIT.", parse_mode="Markdown")
        return

    pid       = player_data["player_id"]
    stats     = await faceit.get_player_stats(pid)
    map_stats = await faceit.get_map_stats(pid)

    player_data["stats"]     = stats or {}
    player_data["map_stats"] = map_stats or {}
    player_data["added_at"]  = datetime.now().isoformat()
    player_data["score"]     = calculate_score(player_data)

    storage.add_player(chat_id, player_data)

    text = (
        f"✅ Игрок добавлен!\n\n"
        f"{format_player_stats(player_data)}\n\n"
        f"🏅 Счёт: *{player_data['score']}*\n"
        f"🗺 Карт в статистике: *{len(map_stats)}*"
    )
    await msg.edit_text(text, parse_mode="Markdown")


async def add_friend(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    if not context.args:
        await update.message.reply_text("❌ Укажи ник!\nПример: `/addfriend s1mple`", parse_mode="Markdown")
        return

    raw = context.args[0]
    nickname = normalize_nickname(raw)
    msg = await update.message.reply_text(f"🔍 Ищу *{nickname}*...", parse_mode="Markdown")

    player_data = await faceit.get_player(nickname)
    if not player_data:
        await msg.edit_text(f"❌ Игрок *{nickname}* не найден на FACEIT.", parse_mode="Markdown")
        return

    friend_data = {
        "player_id": player_data["player_id"],
        "nickname": player_data["nickname"],
        "status": "offline"
    }
    storage.add_friend(chat_id, friend_data)
    await msg.edit_text(f"✅ *{nickname}* добавлен в друзья!\nТеперь ты будешь получать уведомления, когда он зайдёт в матч.", parse_mode="Markdown")


def build_friends_keyboard(friends: list) -> InlineKeyboardMarkup:
    rows = []
    for f in friends:
        notif_on = f.get("notifications", True)
        notif_icon = "🔔" if notif_on else "🔕"
        notif_label = f"{notif_icon} {f['nickname']}"
        rows.append([
            InlineKeyboardButton(notif_label, callback_data=f"friend_notif:{f['player_id']}")
        ])
    rows.append([InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")])
    return InlineKeyboardMarkup(rows)


async def list_friends(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    friends = storage.get_friends(chat_id)
    if not friends:
        await update.message.reply_text("📭 Список друзей пуст. `/addfriend <ник>`", parse_mode="Markdown")
        return

    text = "👥 *Список друзей:*\n\n"
    for f in friends:
        status = f.get("status", "offline")
        last_seen = f.get("last_seen")
        notif_on = f.get("notifications", True)
        notif_icon = "🔔" if notif_on else "🔕"

        if status == "in_match":
            status_line = "🟢 В матче"
            last_mid = f.get("last_match_id")
            if last_mid:
                status_line += f" · [смотреть](https://www.faceit.com/en/cs2/room/{last_mid})"
        else:
            status_line = "⚫️ Не в матче"
            if last_seen:
                try:
                    dt = datetime.fromisoformat(last_seen)
                    diff = int((datetime.now() - dt).total_seconds() / 60)
                    if diff < 60:
                        ago = f"{diff} мин. назад"
                    elif diff < 1440:
                        ago = f"{diff // 60} ч. назад"
                    else:
                        ago = f"{diff // 1440} д. назад"
                    status_line += f" · последний раз в матче {ago}"
                except Exception:
                    pass

        text += f"{notif_icon} *{f['nickname']}* — {status_line}\n"

    text += "\n_Нажми на имя друга чтобы включить/выключить уведомления_"
    await update.message.reply_text(text, parse_mode="Markdown",
                                    disable_web_page_preview=True,
                                    reply_markup=build_friends_keyboard(friends))


async def remove_friend(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    if not context.args:
        await update.message.reply_text("❌ Укажи ник!\nПример: `/removefriend s1mple`", parse_mode="Markdown")
        return
    nickname = context.args[0]
    if storage.remove_friend(chat_id, nickname):
        await update.message.reply_text(f"🗑 *{nickname}* удалён из друзей.", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ *{nickname}* не найден в друзьях.", parse_mode="Markdown")


async def list_players(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    players = storage.get_players(chat_id)
    if not players:
        await update.message.reply_text("📭 Список пуст. `/add <ник>`", parse_mode="Markdown")
        return

    text = f"📋 *Игроки* ({len(players)}):\n\n"
    for p in players:
        text += f"• *{p['nickname']}* — Lvl {p.get('level','?')} | {p.get('elo','?')} ELO\n"

    kb = [
        [
            InlineKeyboardButton("🔄 Обновить", callback_data="refresh_all"),
            InlineKeyboardButton("📊 Сравнить", callback_data="compare_all"),
            InlineKeyboardButton("🗺 Карты",    callback_data="maps_all"),
        ],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")],
    ]
    await update.message.reply_text(text, parse_mode="Markdown",
                                    reply_markup=InlineKeyboardMarkup(kb))


async def player_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text(
            "❌ Укажи ник.\nПример: `/stats s1mple` или `/stats s1mple 7`",
            parse_mode="Markdown"
        )
        return

    nickname = normalize_nickname(context.args[0])
    period   = context.args[1].lower() if len(context.args) >= 2 else "all"
    aliases  = {
        "7":"7","7d":"7","7days":"7",
        "30":"30","30d":"30","30days":"30",
        "all":"all","все":"all","всё":"all",
        "5":"last5","last5":"last5","5m":"last5","5матчей":"last5",
    }
    period = aliases.get(period)
    if not period:
        await update.message.reply_text(
            "❌ Период: `7`, `30`, `all` или `5` (последние 5 матчей).\nПример: `/stats s1mple 5`",
            parse_mode="Markdown"
        )
        return

    msg = await update.message.reply_text(
        f"🔎 Загружаю статистику *{nickname}* за *{period_label(period)}*...",
        parse_mode="Markdown"
    )
    try:
        player = await load_player_stats_for_period(nickname, period)
    except Exception as e:
        logger.error(f"player_stats error for {nickname}: {e}")
        await msg.edit_text(
            f"❌ Ошибка при загрузке *{nickname}*. Попробуй ещё раз.",
            parse_mode="Markdown"
        )
        return
    if not player:
        await msg.edit_text(f"❌ Игрок *{nickname}* не найден на FACEIT.", parse_mode="Markdown")
        return

    text = (
        format_last5_stats(player)
        if period == "last5"
        else format_period_stats(player, period)
    )
    await msg.edit_text(
        text,
        parse_mode="Markdown",
        reply_markup=build_stats_keyboard(player["nickname"])
    )


async def compare_players(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)

    if len(context.args) >= 2:
        nick1 = normalize_nickname(context.args[0])
        nick2 = normalize_nickname(context.args[1])
        msg = await update.message.reply_text(
            f"🔎 Загружаю *{nick1}* и *{nick2}*...", parse_mode="Markdown"
        )
        p1 = await load_player_for_compare(nick1)
        p2 = await load_player_for_compare(nick2)
        missing = [n for n, p in [(nick1,p1),(nick2,p2)] if not p]
        if missing:
            await msg.edit_text(
                f"❌ Не нашёл на FACEIT: *{', '.join(missing)}*", parse_mode="Markdown"
            )
            return
        _kb = [[InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]]
        await msg.edit_text(build_two_players_compare(p1, p2), parse_mode="Markdown",
                            reply_markup=InlineKeyboardMarkup(_kb))
        return

    if len(context.args) == 1:
        await update.message.reply_text(
            "❌ Укажи два ника.\nПример: `/compare s1mple m0NESY`", parse_mode="Markdown"
        )
        return

    players = storage.get_players(chat_id)
    if not players:
        await update.message.reply_text("📭 Нет игроков. `/add <ник>`", parse_mode="Markdown")
        return

    msg = await update.message.reply_text("📊 Составляю сравнение...", parse_mode="Markdown")
    sp     = sorted(players, key=lambda x: x.get("score", 0), reverse=True)
    medals = ["🥇", "🥈", "🥉"]

    text = "🏆 *Рейтинг игроков*\n\n"
    for i, p in enumerate(sp):
        medal = medals[i] if i < 3 else f"{i+1}."
        text += f"{medal} {format_player_stats(p)}\n    🏅 Счёт: *{p.get('score',0)}*\n\n"

    if len(sp) >= 2:
        p1, p2 = sp[0], sp[1]
        s1, s2 = p1.get("stats", {}), p2.get("stats", {})

        def cmp(v1, v2, fmt=".2f"):
            f1, f2 = sf(v1), sf(v2)
            return f"{'✅' if f1>=f2 else '❌'} `{f1:{fmt}}` vs `{f2:{fmt}}` {'✅' if f2>f1 else '❌'}"

        text += "━━━━━━━━━━━━━━━━━━━\n"
        text += f"📈 *{p1['nickname']}* vs *{p2['nickname']}*\n"
        text += f"ELO: {cmp(p1.get('elo',0), p2.get('elo',0), '.0f')}\n"
        text += f"K/D: {cmp(s1.get('Average K/D Ratio',0), s2.get('Average K/D Ratio',0))}\n"
        text += f"K/R: {cmp(s1.get('Average K/R Ratio',0), s2.get('Average K/R Ratio',0))}\n"
        text += f"HS%: {cmp(s1.get('Average Headshots %',0), s2.get('Average Headshots %',0), '.0f')}\n"
        text += f"WR%: {cmp(s1.get('Win Rate %',0), s2.get('Win Rate %',0), '.0f')}\n"

    updated = storage.get_last_update(chat_id)
    if updated:
        text += f"\n_Обновлено: {updated}_"
    kb = [[InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]]
    await msg.edit_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))


async def maps_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    players = storage.get_players(chat_id)
    if not players:
        await update.message.reply_text("📭 Нет игроков. `/add <ник>`", parse_mode="Markdown")
        return
    msg = await update.message.reply_text("🗺 Загружаю карты...", parse_mode="Markdown")
    kb = [[InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]]
    await msg.edit_text(build_maps_text(players), parse_mode="Markdown",
                        reply_markup=InlineKeyboardMarkup(kb))


async def refresh_all(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    players = storage.get_players(chat_id)
    if not players:
        await update.message.reply_text("📭 Нет игроков.")
        return

    msg = await update.message.reply_text(
        f"🔄 Обновляю {len(players)} игроков...", parse_mode="Markdown"
    )
    ok = 0
    for player in players:
        try:
            fresh = await faceit.get_player(player["nickname"])
            if fresh:
                pid = fresh["player_id"]
                fresh["stats"]     = await faceit.get_player_stats(pid) or {}
                fresh["map_stats"] = await faceit.get_map_stats(pid) or {}
                fresh["score"]     = calculate_score(fresh)
                fresh["added_at"]  = player.get("added_at", datetime.now().isoformat())
                storage.update_player(chat_id, fresh)
                ok += 1
        except Exception as e:
            logger.error(f"Error updating {player['nickname']}: {e}")

    storage.set_last_update(chat_id, datetime.now().strftime("%d.%m.%Y %H:%M"))
    await msg.edit_text(
        f"✅ Обновлено {ok}/{len(players)} игроков!\n"
        f"Используй /compare или /maps", parse_mode="Markdown"
    )


async def remove_player(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    if not context.args:
        await update.message.reply_text("❌ Укажи ник!\nПример: `/remove s1mple`", parse_mode="Markdown")
        return
    nickname = context.args[0]
    if storage.remove_player(chat_id, nickname):
        await update.message.reply_text(f"🗑 *{nickname}* удалён.", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ *{nickname}* не найден.", parse_mode="Markdown")


async def match_analysis(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text(
            "❌ Укажи ссылку на матч!\n"
            "Пример: `/match https://www.faceit.com/en/cs2/room/1-xxxxxxxx-...`",
            parse_mode="Markdown"
        )
        return

    raw      = context.args[0]
    match_id = extract_match_id(raw)
    if not match_id:
        await update.message.reply_text(
            "❌ Не могу распознать ссылку.\n"
            "Пример: `/match https://www.faceit.com/en/cs2/room/1-xxxxxxxx-...`",
            parse_mode="Markdown"
        )
        return

    msg = await update.message.reply_text(
        "🔍 Загружаю матч...\n_Это займёт 15–30 секунд_",
        parse_mode="Markdown"
    )

    match_data = await faceit.get_match(match_id)
    if not match_data:
        await msg.edit_text("❌ Матч не найден. Проверь ссылку.", parse_mode="Markdown")
        return

    teams      = match_data.get("teams", {})
    team1_info = teams.get("faction1", {})
    team2_info = teams.get("faction2", {})
    t1_name    = team1_info.get("name", "Команда 1")
    t2_name    = team2_info.get("name", "Команда 2")
    t1_roster  = team1_info.get("roster", [])
    t2_roster  = team2_info.get("roster", [])
    t1_ids     = [m.get("player_id","") for m in t1_roster]
    t2_ids     = [m.get("player_id","") for m in t2_roster]

    voted_map = ""
    voting    = match_data.get("voting", {})
    if voting:
        picked = voting.get("map", {}).get("pick", [])
        if picked:
            voted_map = MAP_NAMES.get(picked[-1], picked[-1])

    match_info = {
        "team1_name": t1_name,
        "team2_name": t2_name,
        "status":     match_data.get("status", ""),
        "voting_map": voted_map,
    }

    await msg.edit_text(
        f"⏳ *{t1_name}* vs *{t2_name}*\nЗагружаю статистику игроков...",
        parse_mode="Markdown"
    )

    async def load_roster(roster):
        result = []
        for member in roster:
            nick = member.get("nickname", "")
            if not nick:
                continue
            p = await load_player_for_compare(nick)
            if p:
                result.append(p)
        return result

    team1_players = await load_roster(t1_roster)
    team2_players = await load_roster(t2_roster)

    if not team1_players and not team2_players:
        await msg.edit_text("❌ Не удалось загрузить данные игроков.", parse_mode="Markdown")
        return

    compare_text = build_match_compare_text(match_info, team1_players, team2_players)
    maps_text    = build_match_maps_text(team1_players, team2_players, t1_name, t2_name)

    ingame_stats = await faceit.get_match_player_stats(match_id)
    ingame_text  = ""
    if ingame_stats:
        ingame_text = build_match_ingame_text(match_info, ingame_stats, t1_ids, t2_ids)

    context.bot_data[f"match_{match_id}"] = {
        "compare_text": compare_text,
        "maps_text":    maps_text,
        "ingame_text":  ingame_text,
        "match_id":     match_id,
    }

    row = [InlineKeyboardButton("🗺 Карты", callback_data=f"match_maps:{match_id}")]
    if ingame_text:
        row.append(InlineKeyboardButton("🎮 Статистика матча", callback_data=f"match_ingame:{match_id}"))
    kb = InlineKeyboardMarkup([row, [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]])

    await msg.edit_text(compare_text, parse_mode="Markdown", reply_markup=kb)


# ─── Кнопки Reply-keyboard ─────────────────────────────────

async def handle_text_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text    = update.message.text
    chat_id = str(update.effective_chat.id)

    # ── Ожидаем ввод после нажатия Match / Stats ──
    waiting = context.user_data.get("waiting")

    if waiting == "match_url":
        context.user_data.pop("waiting", None)
        context.args = [text]
        await match_analysis(update, context)
        return

    if waiting == "stats_nick":
        context.user_data.pop("waiting", None)
        raw = text.strip()
        nickname = normalize_nickname(raw)
        context.args = [nickname]
        await player_stats(update, context)
        return

    # ── Обычные кнопки ──
    if text == "🎮 Match":
        context.user_data["waiting"] = "match_url"
        await update.message.reply_text(
            "🎮 Отправь ссылку на матч FACEIT:\n"
            "Пример: `https://www.faceit.com/en/cs2/room/...`",
            parse_mode="Markdown"
        )
    elif text == "📊 Stats":
        context.user_data["waiting"] = "stats_nick"
        await update.message.reply_text(
            "📊 Отправь ник или ссылку на профиль FACEIT:\n"
            "Пример: `s1mple` или `https://www.faceit.com/en/players/s1mple`",
            parse_mode="Markdown"
        )
    elif text == "🗺 Карты":
        await maps_stats(update, context)
    elif text == "🔄 Обновить":
        await refresh_all(update, context)
    elif text == "📋 Список":
        await list_players(update, context)
    elif text == "👥 Друзья":
        await list_friends(update, context)
    else:
        # Неизвестный текст — сбрасываем состояние если было
        context.user_data.pop("waiting", None)


# ─── Inline-кнопки ─────────────────────────────────────────

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query   = update.callback_query
    await query.answer()
    chat_id = str(query.message.chat.id)
    players = storage.get_players(chat_id)

    if query.data.startswith("friend_notif:"):
        player_id = query.data.split(":", 1)[1]
        new_state = storage.toggle_friend_notifications(chat_id, player_id)
        state_text = "включены 🔔" if new_state else "выключены 🔕"
        friends = storage.get_friends(chat_id)
        friend = next((f for f in friends if f.get("player_id") == player_id), None)
        nick = friend["nickname"] if friend else player_id

        # Перестроим текст и клавиатуру
        text = "👥 *Список друзей:*\n\n"
        for f in friends:
            status = f.get("status", "offline")
            last_seen = f.get("last_seen")
            notif_on = f.get("notifications", True)
            notif_icon = "🔔" if notif_on else "🔕"

            if status == "in_match":
                status_line = "🟢 В матче"
                last_mid = f.get("last_match_id")
                if last_mid:
                    status_line += f" · смотреть матч"
            else:
                status_line = "⚫️ Не в матче"
                if last_seen:
                    try:
                        dt = datetime.fromisoformat(last_seen)
                        diff = int((datetime.now() - dt).total_seconds() / 60)
                        if diff < 60:
                            ago = f"{diff} мин. назад"
                        elif diff < 1440:
                            ago = f"{diff // 60} ч. назад"
                        else:
                            ago = f"{diff // 1440} д. назад"
                        status_line += f" · последний раз в матче {ago}"
                    except Exception:
                        pass

            text += f"{notif_icon} *{f['nickname']}* — {status_line}\n"

        text += f"\n_Уведомления для *{nick}*: {state_text}_"
        await query.edit_message_text(
            text, parse_mode="Markdown",
            reply_markup=build_friends_keyboard(friends)
        )
        return

    if query.data.startswith("stats:"):
        _, period, nickname = query.data.split(":", 2)
        await query.edit_message_text(
            f"🔎 Загружаю *{nickname}* за *{period_label(period)}*...",
            parse_mode="Markdown"
        )
        try:
            player = await load_player_stats_for_period(nickname, period)
        except Exception as e:
            logger.error(f"stats callback error for {nickname}: {e}")
            await query.edit_message_text(
                f"❌ Ошибка при загрузке статистики *{nickname}*.\nПопробуй ещё раз.",
                parse_mode="Markdown"
            )
            return
        if not player:
            await query.edit_message_text(
                f"❌ Игрок *{nickname}* не найден.", parse_mode="Markdown"
            )
            return
        text = (
            format_last5_stats(player)
            if period == "last5"
            else format_period_stats(player, period)
        )
        await query.edit_message_text(
            text,
            parse_mode="Markdown",
            reply_markup=build_stats_keyboard(player["nickname"])
        )

    elif query.data == "main_menu":
        await query.edit_message_text(
            "🏠 *Главное меню*\n\nВыбери действие с помощью кнопок ниже.",
            parse_mode="Markdown"
        )
        await context.bot.send_message(
            chat_id=query.message.chat.id,
            text="👇 Используй кнопки:",
            reply_markup=MAIN_KEYBOARD
        )

    elif query.data == "refresh_all":
        await query.edit_message_text(f"🔄 Обновляю {len(players)} игроков...")
        ok = 0
        for player in players:
            try:
                fresh = await faceit.get_player(player["nickname"])
                if fresh:
                    pid = fresh["player_id"]
                    fresh["stats"]     = await faceit.get_player_stats(pid) or {}
                    fresh["map_stats"] = await faceit.get_map_stats(pid) or {}
                    fresh["score"]     = calculate_score(fresh)
                    fresh["added_at"]  = player.get("added_at")
                    storage.update_player(chat_id, fresh)
                    ok += 1
            except Exception as e:
                logger.error(f"Error: {e}")
        storage.set_last_update(chat_id, datetime.now().strftime("%d.%m.%Y %H:%M"))
        await query.edit_message_text(f"✅ Обновлено {ok}/{len(players)}! /compare или /maps")

    elif query.data == "compare_all":
        sp     = sorted(players, key=lambda x: x.get("score", 0), reverse=True)
        medals = ["🥇", "🥈", "🥉"]
        text   = "🏆 *Рейтинг игроков*\n\n"
        for i, p in enumerate(sp):
            medal = medals[i] if i < 3 else f"{i+1}."
            text += f"{medal} {format_player_stats(p)}\n    🏅 Счёт: *{p.get('score',0)}*\n\n"
        kb = [[InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]]
        await query.edit_message_text(text, parse_mode="Markdown",
                                      reply_markup=InlineKeyboardMarkup(kb))

    elif query.data == "maps_all":
        kb = [[InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]]
        await query.edit_message_text(build_maps_text(players), parse_mode="Markdown",
                                      reply_markup=InlineKeyboardMarkup(kb))

    elif query.data.startswith("match_maps:"):
        match_id = query.data.split(":", 1)[1]
        cached   = context.bot_data.get(f"match_{match_id}")
        if not cached:
            await query.edit_message_text("❌ Данные устарели. Запусти /match заново.", parse_mode="Markdown")
            return
        row = [InlineKeyboardButton("📊 Общее сравнение", callback_data=f"match_compare:{match_id}")]
        if cached.get("ingame_text"):
            row.append(InlineKeyboardButton("🎮 Статистика матча", callback_data=f"match_ingame:{match_id}"))
        await query.edit_message_text(
            cached["maps_text"], parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([row, [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]])
        )

    elif query.data.startswith("match_compare:"):
        match_id = query.data.split(":", 1)[1]
        cached   = context.bot_data.get(f"match_{match_id}")
        if not cached:
            await query.edit_message_text("❌ Данные устарели. Запусти /match заново.", parse_mode="Markdown")
            return
        row = [InlineKeyboardButton("🗺 Карты", callback_data=f"match_maps:{match_id}")]
        if cached.get("ingame_text"):
            row.append(InlineKeyboardButton("🎮 Статистика матча", callback_data=f"match_ingame:{match_id}"))
        await query.edit_message_text(
            cached["compare_text"], parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([row, [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]])
        )

    elif query.data.startswith("match_ingame:"):
        match_id = query.data.split(":", 1)[1]
        cached   = context.bot_data.get(f"match_{match_id}")
        if not cached or not cached.get("ingame_text"):
            await query.edit_message_text("❌ Статистика матча недоступна.", parse_mode="Markdown")
            return
        row = [
            InlineKeyboardButton("📊 Сравнение",  callback_data=f"match_compare:{match_id}"),
            InlineKeyboardButton("🗺 Карты",       callback_data=f"match_maps:{match_id}"),
        ]
        await query.edit_message_text(
            cached["ingame_text"], parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([row, [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]])
        )


# ─── main ──────────────────────────────────────────────────

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    # Commands
    app.add_handler(CommandHandler("start",   start))
    app.add_handler(CommandHandler("help",    start))
    app.add_handler(CommandHandler("add",     add_player))
    app.add_handler(CommandHandler("addfriend", add_friend))
    app.add_handler(CommandHandler("friends", list_friends))
    app.add_handler(CommandHandler("removefriend", remove_friend))
    app.add_handler(CommandHandler("list",    list_players))
    app.add_handler(CommandHandler("stats",   player_stats))
    app.add_handler(CommandHandler("compare", compare_players))
    app.add_handler(CommandHandler("maps",    maps_stats))
    app.add_handler(CommandHandler("refresh", refresh_all))
    app.add_handler(CommandHandler("remove",  remove_player))
    app.add_handler(CommandHandler("match",   match_analysis))

    # Reply-keyboard кнопки
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_buttons))

    # Inline-кнопки
    app.add_handler(CallbackQueryHandler(button_callback))

    # Авто-обновление ELO каждые 24 часа
    app.job_queue.run_repeating(auto_refresh_job, interval=86400, first=3600)
    
    # Проверка друзей на наличие активного матча (каждые 3 минуты)
    app.job_queue.run_repeating(friends_status_job, interval=180, first=10)

    logger.info("Bot started!")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()