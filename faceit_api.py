import aiohttp
import logging
import time

logger = logging.getLogger(__name__)
FACEIT_DATA = "https://open.faceit.com/data/v4"

MAP_NAMES_SHORT = {
    "de_ancient":  "Ancient",  "de_anubis":   "Anubis",
    "de_dust2":    "Dust2",    "de_inferno":  "Inferno",
    "de_mirage":   "Mirage",   "de_nuke":     "Nuke",
    "de_overpass": "Overpass", "de_vertigo":  "Vertigo",
    "de_train":    "Train",
}


class FaceitAPI:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json"
        }

    async def _get(self, url: str, params: dict = None) -> dict | None:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    url, headers=self.headers, params=params,
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    logger.warning(f"API {url} returned {resp.status}")
                    return None
        except Exception as e:
            logger.error(f"Request error: {e}")
            return None

    async def get_player(self, nickname: str) -> dict | None:
        # Сначала пробуем search endpoint
        search_url = f"{FACEIT_DATA}/search/players"
        search_data = await self._get(search_url, params={"nickname": nickname, "limit": 1})

        player_id = None

        if search_data and search_data.get("items"):
            # Берем первый результат поиска
            player_id = search_data["items"][0].get("player_id")

        if not player_id:
            # Запасной вариант - старый endpoint
            url = f"{FACEIT_DATA}/players"
            data = await self._get(url, params={"nickname": nickname})
            if not data:
                return None
            player_id = data.get("player_id")

        if not player_id:
            return None

        # Получаем полную информацию об игроке по ID
        player_url = f"{FACEIT_DATA}/players/{player_id}"
        data = await self._get(player_url)
        if not data:
            return None

        games = data.get("games", {})
        # Если games это список, конвертируем в словарь
        if isinstance(games, list):
            games = {g.get("name", ""): g for g in games if isinstance(g, dict)}

        game_data = games.get("cs2") or games.get("csgo") or {}

        return {
            "player_id": player_id,
            "nickname": data.get("nickname", nickname),
            "avatar": data.get("avatar", ""),
            "country": data.get("country", ""),
            "faceit_url": data.get("faceit_url", "").replace("{lang}", "en"),
            "elo": game_data.get("faceit_elo", 0),
            "level": game_data.get("skill_level", 1),
        }

    async def get_player_active_match(self, player_id: str) -> dict | None:
        """Проверяет активный матч игрока."""
        # Сначала проверяем через основной endpoint игрока
        url = f"{FACEIT_DATA}/players/{player_id}"
        data = await self._get(url)
        if data:
            # Проверяем есть ли активный матч в games -> cs2
            games = data.get("games", {})
            for game in ("cs2", "csgo"):
                game_data = games.get(game, {})
                # Некоторые версии API возвращают match_id текущего матча здесь
                current_match_id = game_data.get("current_match_id")
                if current_match_id:
                    match_data = await self._get(f"{FACEIT_DATA}/matches/{current_match_id}")
                    if match_data:
                        status = match_data.get("status", "").upper()
                        if status in ("ONGOING", "READY", "CONFIGURING", "VOTING", "MANUAL_RESULT", "CHECK_IN"):
                            match_data["match_id"] = current_match_id
                            return match_data

        # Запасной вариант: проверяем через историю матчей
        for game in ("cs2", "csgo"):
            hist_url = f"{FACEIT_DATA}/players/{player_id}/history"
            hist = await self._get(hist_url, params={"game": game, "limit": 1})
            if not hist or not hist.get("items"):
                continue
            match = hist["items"][0]
            match_id = match.get("match_id")
            if not match_id:
                continue
            # Запрашиваем сам матч чтобы получить актуальный статус
            match_data = await self._get(f"{FACEIT_DATA}/matches/{match_id}")
            if not match_data:
                continue
            status = match_data.get("status", "").upper()
            if status in ("ONGOING", "READY", "CONFIGURING", "VOTING", "MANUAL_RESULT", "CHECK_IN"):
                match_data["match_id"] = match_id
                return match_data
            break  # Если последний матч уже завершён — значит не в игре
        return None

    def _extract_stats(self, raw: dict) -> dict:
        def norm_key(key: str) -> str:
            return "".join(ch.lower() for ch in str(key) if ch.isalnum())

        normalized_raw = {norm_key(k): v for k, v in raw.items()}

        def pick(*keys):
            for key in keys:
                if key in raw and raw[key] not in (None, "", "0.00", "0"):
                    return raw[key]
                normalized_key = norm_key(key)
                value = normalized_raw.get(normalized_key)
                if value not in (None, "", "0.00", "0"):
                    return value
            for key in keys:
                if key in raw:
                    return raw[key]
                normalized_key = norm_key(key)
                if normalized_key in normalized_raw:
                    return normalized_raw[normalized_key]
            return "0"

        def safe_float(value, default=0.0) -> float:
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        def calc_kr() -> str:
            kr = pick(
                "Average K/R Ratio", "Average K/R", "K/R Ratio", "K/R",
                "Average Kills per Round", "Kills per Round",
                "Average Kills/Round", "Average Kills / Round",
                "Avg K/R", "Avg Kills per Round", "Avg Kills/Round", "m11", "m12",
            )
            if safe_float(kr) > 0:
                return kr
            kills = safe_float(pick("Kills", "Total Kills"))
            rounds = safe_float(pick("Rounds", "Total Rounds", "Rounds Played"))
            if kills > 0 and rounds > 0:
                return f"{kills / rounds:.2f}"
            return kr

        return {
            "Matches": pick("Matches", "m1"),
            "Win Rate %": pick("Win Rate %", "Win Rate", "m2"),
            "Average K/D Ratio": pick("Average K/D Ratio", "Average K/D", "K/D Ratio", "K/D", "m10"),
            "Average K/R Ratio": calc_kr(),
            "Average Headshots %": pick(
                "Average Headshots %", "Average Headshots",
                "Headshots %", "Headshots per Match", "m13",
            ),
            "Current Win Streak": pick("Current Win Streak", "m3"),
            "Longest Win Streak": pick("Longest Win Streak", "m5"),
        }

    async def get_player_stats(self, player_id: str) -> dict:
        for game in ("cs2", "csgo"):
            url = f"{FACEIT_DATA}/players/{player_id}/stats/{game}"
            data = await self._get(url)
            if not data:
                continue
            lifetime = data.get("lifetime", {})
            if lifetime:
                return self._extract_stats(lifetime)
        return {}

    async def get_map_stats(self, player_id: str) -> dict:
        for game in ("cs2", "csgo"):
            url = f"{FACEIT_DATA}/players/{player_id}/stats/{game}"
            data = await self._get(url)
            if not data:
                continue
            segments = data.get("segments", [])
            maps = {}
            for seg in segments:
                if seg.get("type", "").lower() != "map":
                    continue
                label = seg.get("label", "").lower()
                if not label.startswith("de_"):
                    label = "de_" + label.lower().replace(" ", "_")
                raw_stats = seg.get("stats", {})
                extracted = self._extract_stats(raw_stats)
                extracted["Matches"] = raw_stats.get("Matches", extracted.get("Matches", "0"))
                maps[label] = extracted
            if maps:
                return maps
        return {}

    async def get_player_history(self, player_id: str, days: int, limit: int = 100) -> list:
        url = f"{FACEIT_DATA}/players/{player_id}/history"
        now = int(time.time())
        params = {
            "game": "cs2",
            "from": now - days * 24 * 60 * 60,
            "to": now,
            "offset": 0,
            "limit": limit,
        }
        data = await self._get(url, params=params)
        if not data:
            params["game"] = "csgo"
            data = await self._get(url, params=params)
        return data.get("items", []) if data else []

    async def get_match(self, match_id: str) -> dict | None:
        url = f"{FACEIT_DATA}/matches/{match_id}"
        return await self._get(url)

    async def get_match_stats(self, match_id: str) -> dict:
        url = f"{FACEIT_DATA}/matches/{match_id}/stats"
        return await self._get(url) or {}

    def _find_player_match_stats(self, match_stats: dict, player_id: str) -> dict | None:
        for round_data in match_stats.get("rounds", []):
            for team in round_data.get("teams", []):
                for player in team.get("players", []):
                    if player.get("player_id") == player_id:
                        stats = dict(player.get("player_stats", {}))
                        stats["_round_stats"] = round_data.get("round_stats", {})
                        return stats
        return None

    async def get_match_player_stats(self, match_id: str) -> dict:
        data = await self.get_match_stats(match_id)
        result = {}
        for round_data in data.get("rounds", []):
            round_stats = round_data.get("round_stats", {})
            for team in round_data.get("teams", []):
                team_id = team.get("team_id", "")
                for player in team.get("players", []):
                    pid = player.get("player_id", "")
                    ps = player.get("player_stats", {})
                    result[pid] = {
                        "nickname":  player.get("nickname", ""),
                        "kills":     self._to_float(ps.get("Kills", 0)),
                        "deaths":    self._to_float(ps.get("Deaths", 0)),
                        "assists":   self._to_float(ps.get("Assists", 0)),
                        "hs":        self._to_float(ps.get("Headshots", 0)),
                        "hs_pct":    self._to_float(ps.get("Headshots %", 0)),
                        "kd":        self._to_float(ps.get("K/D Ratio", 0)),
                        "kr":        self._to_float(ps.get("K/R Ratio", 0)),
                        "mvps":      self._to_float(ps.get("MVPs", 0)),
                        "result":    str(ps.get("Result", "0")),
                        "team_id":   team_id,
                    }
        return result

    async def get_player_period_stats(self, player_id: str, days: int) -> dict:
        import asyncio
        matches = await self.get_player_history(player_id, days)
        if not matches:
            return {}

        match_ids = [m.get("match_id") for m in matches if m.get("match_id")]
        all_stats = await asyncio.gather(
            *[self.get_match_stats(mid) for mid in match_ids],
            return_exceptions=True
        )

        total_matches = 0
        wins = 0
        kills = 0.0
        deaths = 0.0
        headshots = 0.0
        rounds = 0.0
        kr_sum = 0.0
        kr_count = 0

        for match_stats in all_stats:
            if isinstance(match_stats, Exception) or not match_stats:
                continue
            player_stats = self._find_player_match_stats(match_stats, player_id)
            if not player_stats:
                continue

            total_matches += 1
            kills     += self._to_float(player_stats.get("Kills"))
            deaths    += self._to_float(player_stats.get("Deaths"))
            headshots += self._to_float(player_stats.get("Headshots"))

            round_stats = player_stats.get("_round_stats", {})
            match_rounds = self._to_float(
                player_stats.get("Rounds")
                or player_stats.get("Rounds Played")
                or round_stats.get("Rounds")
            )
            rounds += match_rounds

            kr = self._to_float(
                player_stats.get("K/R Ratio")
                or player_stats.get("K/R")
                or player_stats.get("Average K/R Ratio")
            )
            if kr > 0:
                kr_sum += kr
                kr_count += 1

            if str(player_stats.get("Result", "")).lower() in ("1", "win", "won", "true"):
                wins += 1

        kd = kills / deaths if deaths > 0 else kills
        if rounds > 0:
            kr = kills / rounds
        elif kr_count > 0:
            kr = kr_sum / kr_count
        else:
            kr = 0.0
        wr = wins * 100 / total_matches if total_matches > 0 else 0.0
        hs = headshots * 100 / kills if kills > 0 else 0.0

        return {
            "Matches": str(total_matches),
            "Win Rate %": f"{wr:.0f}",
            "Average K/D Ratio": f"{kd:.2f}",
            "Average K/R Ratio": f"{kr:.2f}",
            "Average Headshots %": f"{hs:.0f}",
            "Kills": str(int(kills)),
            "Deaths": str(int(deaths)),
            "Headshots": str(int(headshots)),
        }

    async def get_player_last_n_stats(self, player_id: str, n: int = 5) -> dict:
        """Статистика за последние N матчей (параллельные запросы)."""
        import asyncio
        url = f"{FACEIT_DATA}/players/{player_id}/history"
        params = {"game": "cs2", "offset": 0, "limit": n}
        data = await self._get(url, params=params)
        if not data or not data.get("items"):
            params["game"] = "csgo"
            data = await self._get(url, params=params)

        matches = (data.get("items", []) if data else [])[:n]
        if not matches:
            return {}

        # Загружаем все матчи параллельно
        match_ids = [m.get("match_id") for m in matches if m.get("match_id")]
        all_stats = await asyncio.gather(
            *[self.get_match_stats(mid) for mid in match_ids],
            return_exceptions=True
        )

        total_matches = 0
        wins = 0
        kills = 0.0
        deaths = 0.0
        headshots = 0.0
        rounds = 0.0
        kr_sum = 0.0
        kr_count = 0
        match_results = []

        for match_stats in all_stats:
            if isinstance(match_stats, Exception) or not match_stats:
                continue
            player_stats = self._find_player_match_stats(match_stats, player_id)
            if not player_stats:
                continue

            total_matches += 1
            k  = self._to_float(player_stats.get("Kills"))
            d  = self._to_float(player_stats.get("Deaths"))
            hs = self._to_float(player_stats.get("Headshots"))
            kills     += k
            deaths    += d
            headshots += hs

            round_stats  = player_stats.get("_round_stats", {})
            match_rounds = self._to_float(
                player_stats.get("Rounds")
                or player_stats.get("Rounds Played")
                or round_stats.get("Rounds")
            )
            rounds += match_rounds

            kr = self._to_float(
                player_stats.get("K/R Ratio")
                or player_stats.get("K/R")
                or player_stats.get("Average K/R Ratio")
            )
            if kr > 0:
                kr_sum  += kr
                kr_count += 1

            won = str(player_stats.get("Result", "")).lower() in ("1", "win", "won", "true")
            if won:
                wins += 1

            map_name = round_stats.get("Map", "")
            score    = round_stats.get("Score", "")
            match_results.append({
                "map":   MAP_NAMES_SHORT.get(map_name, map_name) if map_name else "?",
                "score": score,
                "won":   won,
                "k":     int(k),
                "d":     int(d),
                "hs":    int(hs),
                "kd":    round(k / d, 2) if d > 0 else round(k, 2),
            })

        kd = kills / deaths if deaths > 0 else kills
        if rounds > 0:
            kr = kills / rounds
        elif kr_count > 0:
            kr = kr_sum / kr_count
        else:
            kr = 0.0
        wr = wins * 100 / total_matches if total_matches > 0 else 0.0
        hs_pct = headshots * 100 / kills if kills > 0 else 0.0

        return {
            "Matches":              str(total_matches),
            "Win Rate %":           f"{wr:.0f}",
            "Average K/D Ratio":    f"{kd:.2f}",
            "Average K/R Ratio":    f"{kr:.2f}",
            "Average Headshots %":  f"{hs_pct:.0f}",
            "Kills":                str(int(kills)),
            "Deaths":               str(int(deaths)),
            "Headshots":            str(int(headshots)),
            "match_results":        match_results,
        }

    def _to_float(self, value, default=0.0) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default