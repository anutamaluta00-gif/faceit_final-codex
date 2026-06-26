import json
import os
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class Storage:
    def __init__(self, path: str):
        if not os.path.isabs(path):
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), path)
        self.primary_path = path
        self.fallback_path = os.path.join(
            os.getenv("APPDATA") or os.path.expanduser("~"),
            "FaceitStatsBot",
            os.path.basename(path),
        )
        self.path = self._choose_path()
        self.data = self._load()

    def _choose_path(self) -> str:
        if os.path.exists(self.primary_path):
            return self.primary_path
        if os.path.exists(self.fallback_path):
            return self.fallback_path
        return self.primary_path

    def _load(self) -> dict:
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Failed to load storage: {e}")
        return {}

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            if self.path != self.fallback_path:
                logger.error(f"Failed to save storage to {self.path}: {e}")
                try:
                    self.path = self.fallback_path
                    os.makedirs(os.path.dirname(self.path), exist_ok=True)
                    with open(self.path, "w", encoding="utf-8") as f:
                        json.dump(self.data, f, ensure_ascii=False, indent=2)
                    logger.info(f"Storage switched to fallback path: {self.path}")
                    return
                except Exception as fallback_error:
                    logger.error(f"Failed to save fallback storage: {fallback_error}")
                    return
            logger.error(f"Failed to save storage: {e}")

    def _chat(self, chat_id: str) -> dict:
        if chat_id not in self.data:
            self.data[chat_id] = {"players": [], "friends": [], "last_update": None}
        if "friends" not in self.data[chat_id]:
            self.data[chat_id]["friends"] = []
        return self.data[chat_id]

    def get_all_chats(self) -> list:
        return list(self.data.keys())

    def get_players(self, chat_id: str) -> list:
        return self._chat(chat_id).get("players", [])

    def add_player(self, chat_id: str, player: dict):
        chat = self._chat(chat_id)
        existing = [p for p in chat["players"] if p["nickname"].lower() == player["nickname"].lower()]
        if existing:
            self.update_player(chat_id, player)
            return
        chat["players"].append(player)
        chat["last_update"] = datetime.now().strftime("%d.%m.%Y %H:%M")
        self._save()

    def update_player(self, chat_id: str, player: dict):
        chat = self._chat(chat_id)
        for i, p in enumerate(chat["players"]):
            if p["nickname"].lower() == player["nickname"].lower():
                chat["players"][i] = player
                break
        chat["last_update"] = datetime.now().strftime("%d.%m.%Y %H:%M")
        self._save()

    def remove_player(self, chat_id: str, nickname: str) -> bool:
        chat = self._chat(chat_id)
        before = len(chat["players"])
        chat["players"] = [p for p in chat["players"] if p["nickname"].lower() != nickname.lower()]
        if len(chat["players"]) < before:
            self._save()
            return True
        return False

    def get_last_update(self, chat_id: str) -> str | None:
        return self._chat(chat_id).get("last_update")

    def set_last_update(self, chat_id: str, timestamp: str):
        self._chat(chat_id)["last_update"] = timestamp
        self._save()

    # ─── Методы для работы с друзьями ────────────────────────
    def get_friends(self, chat_id: str) -> list:
        return self._chat(chat_id).get("friends", [])

    def add_friend(self, chat_id: str, friend: dict):
        chat = self._chat(chat_id)
        existing = [f for f in chat["friends"] if f.get("player_id") == friend.get("player_id")]
        if not existing:
            chat["friends"].append(friend)
            self._save()

    def remove_friend(self, chat_id: str, nickname: str) -> bool:
        chat = self._chat(chat_id)
        before = len(chat["friends"])
        chat["friends"] = [f for f in chat["friends"] if f["nickname"].lower() != nickname.lower()]
        if len(chat["friends"]) < before:
            self._save()
            return True
        return False

    def update_friend_status(self, chat_id: str, player_id: str, status: str):
        chat = self._chat(chat_id)
        for f in chat["friends"]:
            if f.get("player_id") == player_id:
                f["status"] = status
                if status == "in_match":
                    f["last_seen"] = datetime.now().isoformat()
                break
        self._save()

    def toggle_friend_notifications(self, chat_id: str, player_id: str) -> bool:
        """Переключает уведомления для друга. Возвращает новое состояние (True = включены)."""
        chat = self._chat(chat_id)
        for f in chat["friends"]:
            if f.get("player_id") == player_id:
                current = f.get("notifications", True)
                f["notifications"] = not current
                self._save()
                return f["notifications"]
        return True

    def update_friend_match(self, chat_id: str, player_id: str, status: str, match_id: str = None):
        chat = self._chat(chat_id)
        for f in chat["friends"]:
            if f.get("player_id") == player_id:
                f["status"] = status
                f["last_seen"] = datetime.now().isoformat()
                if match_id:
                    f["last_match_id"] = match_id
                elif status == "offline":
                    f.pop("last_match_id", None)
                break
        self._save()