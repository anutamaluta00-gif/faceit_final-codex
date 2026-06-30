import asyncio
import sys
import time
sys.path.insert(0, '.')
from faceit_api import FaceitAPI
import os
from dotenv import load_dotenv

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

load_dotenv()

FACEIT_API_KEY = os.getenv("FACEIT_API_KEY")

async def monitor_friend(nickname: str, checks: int = 5):
    """Мониторинг друга в реальном времени"""
    api = FaceitAPI(FACEIT_API_KEY)

    print("=" * 70)
    print(f"REAL-TIME MONITORING: {nickname}")
    print(f"Will check {checks} times every 30 seconds")
    print("=" * 70)

    # Получаем player_id
    player = await api.get_player(nickname)
    if not player:
        print("ERROR: Player not found!")
        return

    player_id = player['player_id']
    print(f"\nPlayer: {player['nickname']} (ID: {player_id})")
    print(f"Level: {player['level']} | ELO: {player['elo']}")
    print()

    for i in range(checks):
        print(f"\n[Check {i+1}/{checks}] {time.strftime('%H:%M:%S')}")
        print("-" * 50)

        # Проверяем историю
        hist_url = f"https://open.faceit.com/data/v4/players/{player_id}/history"
        hist = await api._get(hist_url, params={"game": "cs2", "limit": 1})

        if hist and hist.get("items"):
            match = hist["items"][0]
            match_id = match.get("match_id")

            print(f"Latest match ID: {match_id}")
            print(f"Started: {match.get('started_at')}")
            print(f"Finished: {match.get('finished_at')}")

            if match_id:
                # Проверяем статус
                match_url = f"https://open.faceit.com/data/v4/matches/{match_id}"
                match_data = await api._get(match_url)
                if match_data:
                    status = match_data.get("status", "UNKNOWN")
                    state = match_data.get("state", "")

                    print(f"Status: {status}")
                    if state:
                        print(f"State: {state}")

                    if status in ("ONGOING", "READY", "CONFIGURING", "VOTING", "CHECK_IN"):
                        print(f"\n>>> ACTIVE MATCH DETECTED!")
                        print(f">>> Match URL: https://www.faceit.com/en/cs2/room/{match_id}")
                    else:
                        print(f"\nStatus: Not in active match ({status})")
        else:
            print("No match history found")

        # Проверяем через функцию бота
        active = await api.get_player_active_match(player_id)
        print(f"\nBot function result: {'ACTIVE' if active else 'NO ACTIVE MATCH'}")

        if i < checks - 1:
            print("\nWaiting 30 seconds for next check...")
            await asyncio.sleep(30)

    print("\n" + "=" * 70)
    print("MONITORING COMPLETE")
    print()
    print("POSSIBLE REASONS if no match detected:")
    print("1. Player is in regular CS2 matchmaking (not FACEIT)")
    print("2. Match is in warmup/knife round (not started yet)")
    print("3. FACEIT API has delay (can be 5-10 minutes)")
    print("4. Match just ended and finished recently")
    print("=" * 70)

async def main():
    nickname = input("Enter friend's nickname: ").strip()
    if not nickname:
        print("No nickname provided!")
        return

    checks = input("How many checks? (default 5): ").strip()
    checks = int(checks) if checks.isdigit() else 5

    await monitor_friend(nickname, checks)

if __name__ == "__main__":
    asyncio.run(main())
