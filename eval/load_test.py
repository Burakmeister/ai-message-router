"""Test szczytu ruchu: wysyła wiele zgłoszeń naraz i sprawdza, ile trafiło na other@ przez limit czasu.

Wymaga działającego środowiska (docker compose up -d) i samego Pythona 3, bez dodatkowych pakietów.

    python eval/load_test.py
    python eval/load_test.py --requests 40
"""

import argparse
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

API_URL = "http://localhost:8000/api/v1/messages"
MAILPIT_URL = "http://localhost:8025/api/v1/messages"
MESSAGES = [
    "Nie działa mi komputer",
    "Chciałbym zgłosić urlop na jutro",
    "Potrzebuję PIT-11 za zeszły rok",
    "Nie mam dostępu do VPN",
    "Pytanie o pakiet medyczny",
]


def mailpit_total() -> int:
    with urllib.request.urlopen(MAILPIT_URL) as response:
        return int(json.load(response)["total"])


def send(i: int, started: float) -> tuple[int, str, bool, float]:
    body = json.dumps({"email": f"user{i}@example.com", "message": MESSAGES[i % len(MESSAGES)]})
    request = urllib.request.Request(
        API_URL, body.encode(), {"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(request, timeout=1800) as response:
        result = json.load(response)
    return (
        i,
        result["routed_to"],
        result["fallback_used"],
        time.perf_counter() - started,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--requests", type=int, default=20, help="liczba zgłoszeń wysłanych naraz")
    args = parser.parse_args()

    before = mailpit_total()
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.requests) as pool:
        results = list(pool.map(lambda i: send(i, started), range(args.requests)))

    for i, routed_to, fallback_used, elapsed in sorted(results, key=lambda r: r[3]):
        print(f"{i:3}  {elapsed:6.1f} s  {routed_to:30}  fallback={fallback_used}")
    time.sleep(1)
    fallbacks = sum(r[2] for r in results)
    print(
        f"\nzgłoszeń: {args.requests}, nowych e-maili: {mailpit_total() - before}, "
        f"na other@ przez zabezpieczenie: {fallbacks}, "
        f"ostatnia odpowiedź po {max(r[3] for r in results):.0f} s"
    )


if __name__ == "__main__":
    main()
