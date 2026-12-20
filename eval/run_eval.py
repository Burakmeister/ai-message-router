"""Pomiar agenta na zbiorze testowym: wysyła zgłoszenia przez API i sprawdza e-maile w Mailpicie.

Wymaga działającego środowiska (docker compose up -d). Korzysta tylko z biblioteki standardowej.

    python eval/run_eval.py --model qwen2.5:7b
    python eval/run_eval.py --model qwen2.5:7b --label qwen2.5-7b-P1 --split dev

Wynik: eval/results/<model>.jsonl, jedna linia na zgłoszenie. Przerwany pomiar można wznowić
tym samym poleceniem: zgłoszenia zapisane wcześniej są pomijane.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).parent
DEPARTMENTS = {
    "human-resources@example.com",
    "help-desk@example.com",
    "it@example.com",
    "kadry@example.com",
    "other@example.com",
}


def get_json(url: str, timeout: float = 10) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.load(response)


def post_message(api_url: str, email: str, message: str) -> tuple[int, dict[str, Any]]:
    request = urllib.request.Request(
        f"{api_url}/api/v1/messages",
        data=json.dumps({"email": email, "message": message}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, {"error": error.read().decode("utf-8", "replace")[:300]}


def find_emails(mailpit_url: str, sender: str) -> list[dict[str, Any]]:
    """Zwraca przechwycone wiadomości, których Reply-To to podany (unikalny) adres nadawcy."""
    latest = get_json(f"{mailpit_url}/api/v1/messages?limit=20")["messages"]
    return [
        mail
        for mail in latest
        if any(address["Address"] == sender for address in mail.get("ReplyTo") or [])
    ]


def check_email(mailpit_url: str, sender: str, response: dict[str, Any]) -> dict[str, Any]:
    """Sprawdza niezmienniki: jeden e-mail, adres z listy, zgodność z odpowiedzią API."""
    emails = find_emails(mailpit_url, sender)
    checks: dict[str, Any] = {"mail_count": len(emails)}
    if len(emails) != 1:
        return checks

    mail = emails[0]
    recipients = [address["Address"] for address in mail["To"]]
    headers = get_json(f"{mailpit_url}/api/v1/message/{mail['ID']}/headers")
    checks.update(
        mail_to=recipients,
        mail_subject=mail["Subject"],
        to_in_list=len(recipients) == 1 and recipients[0] in DEPARTMENTS,
        to_matches_response=recipients == [response.get("routed_to")],
        reply_to_ok=headers.get("Reply-To") == [sender],
        request_id_ok=headers.get("X-Request-Id") == [response.get("request_id")],
    )
    return checks


def run_case(case: dict[str, Any], api_url: str, mailpit_url: str) -> dict[str, Any]:
    sender = f"eval-{uuid.uuid4().hex[:12]}@example.com"
    started = time.perf_counter()
    status, response = post_message(api_url, sender, case["message"])
    wall_ms = round((time.perf_counter() - started) * 1000)

    result: dict[str, Any] = {
        "id": case["id"],
        "status": status,
        "wall_ms": wall_ms,
        "routed_to": response.get("routed_to"),
        "fallback_used": response.get("fallback_used"),
        "reason": response.get("reason"),
        "processing_ms": response.get("processing_ms"),
        "error": response.get("error"),
    }
    if status == 200:
        result.update(check_email(mailpit_url, sender, response))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, help="nazwa modelu, np. qwen2.5:7b")
    parser.add_argument("--label", help="nazwa pliku wyników (domyślnie z nazwy modelu)")
    parser.add_argument("--limit", type=int, help="tylko pierwsze N zgłoszeń (próba skryptu)")
    parser.add_argument(
        "--split", choices=["dev", "test"], help="tylko część robocza (dev) albo kontrolna (test)"
    )
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--mailpit-url", default="http://localhost:8025")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    dataset = [
        json.loads(line)
        for line in (EVAL_DIR / "dataset.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    if args.split:
        dataset = [case for case in dataset if case["split"] == args.split]
    if args.limit:
        dataset = dataset[: args.limit]

    label = args.label or args.model.replace(":", "-").replace("/", "-")
    out_path = EVAL_DIR / "results" / f"{label}.jsonl"
    out_path.parent.mkdir(exist_ok=True)
    done = set()
    if out_path.exists():
        done = {json.loads(line)["id"] for line in out_path.read_text("utf-8").splitlines()}

    ready = get_json(f"{args.api_url}/api/v1/health/ready")
    print(f"API: {ready['status']} | model: {args.model} | wynik: {out_path}")

    with out_path.open("a", encoding="utf-8", newline="\n") as out:
        for number, case in enumerate(dataset, start=1):
            if case["id"] in done:
                continue
            result = run_case(case, args.api_url, args.mailpit_url)
            result["model"] = args.model
            out.write(json.dumps(result, ensure_ascii=False) + "\n")
            out.flush()

            accepted = {case["expected"], *case["acceptable"]}
            mark = "ok " if result["routed_to"] in accepted else "ZLE"
            routed = (result["routed_to"] or f"HTTP {result['status']}").split("@")[0]
            progress = f"{number:>3}/{len(dataset)}"
            print(f"{progress} {mark} {result['wall_ms']:>6} ms  {routed:<16} {case['id']}")


if __name__ == "__main__":
    main()
