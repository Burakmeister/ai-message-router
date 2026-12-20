"""Liczy statystyki z plików eval/results/*.jsonl i wypisuje tabele w Markdownie.

    python eval/report.py                    # porównanie modeli na części kontrolnej (test)
    python eval/report.py --split dev        # część robocza
    python eval/report.py --errors qwen2.5-3b  # lista błędów jednego modelu

Zgłoszenie jest trafione, gdy e-mail poszedł do działu oczekiwanego albo dopuszczalnego.
"""

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).parent
OTHER = "other@example.com"
ORDER = ["kadry", "human-resources", "help-desk", "it", "other"]
INVARIANTS = ["to_in_list", "to_matches_response", "reply_to_ok", "request_id_ok"]

Row = dict[str, Any]


def short(address: str | None) -> str:
    return address.split("@")[0] if address else "brak"


def load(split: str) -> dict[str, list[Row]]:
    """Zwraca wyniki każdego modelu połączone z etykietami ze zbioru."""
    cases = {
        case["id"]: case
        for line in (EVAL_DIR / "dataset.jsonl").read_text("utf-8").splitlines()
        if (case := json.loads(line))
    }
    runs: dict[str, list[Row]] = {}
    for path in sorted((EVAL_DIR / "results").glob("*.jsonl")):
        rows = []
        for line in path.read_text("utf-8").splitlines():
            result = json.loads(line)
            case = cases[result["id"]]
            if split in ("all", case["split"]):
                rows.append({**case, **result})
        if rows:
            runs[path.stem] = rows
    return runs


def is_exact(row: Row) -> bool:
    return bool(row["routed_to"] == row["expected"])


def is_correct(row: Row) -> bool:
    return row["routed_to"] in {row["expected"], *row["acceptable"]}


def error_kind(row: Row) -> str:
    if row["status"] != 200:
        return "błąd API"
    if row["fallback_used"]:
        return "zabezpieczenie other@"
    if row["routed_to"] == OTHER:
        return "niepotrzebnie na other@"
    if row["expected"] == OTHER:
        return "sprawa spoza działów trafiła do działu"
    return "zły dział"


def percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "-"


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def summary_table(runs: dict[str, list[Row]]) -> str:
    rows = []
    for model, results in runs.items():
        total = len(results)
        times = sorted(row["wall_ms"] / 1000 for row in results)
        p95 = times[min(total - 1, round(0.95 * total))]
        correct = sum(is_correct(row) for row in results)
        rows.append(
            [
                model,
                str(total),
                percent(sum(is_exact(row) for row in results), total),
                percent(correct, total),
                percent(total - correct, total),
                percent(sum(bool(row["fallback_used"]) for row in results), total),
                f"{statistics.median(times):.1f} s",
                f"{p95:.1f} s",
                f"{times[-1]:.1f} s",
            ]
        )
    header = [
        "Model",
        "Zgłoszeń",
        "Dokładnie oczekiwany dział",
        "Trafione (z dopuszczalnymi)",
        "Do ręcznej poprawki",
        "Zabezpieczenie other@",
        "Czas: mediana",
        "95. percentyl",
        "Maksimum",
    ]
    return table(header, rows)


def group_table(runs: dict[str, list[Row]]) -> str:
    groups = list(dict.fromkeys(row["group"] for results in runs.values() for row in results))
    rows = []
    for name in groups:
        cells = [name]
        for results in runs.values():
            in_group = [row for row in results if row["group"] == name]
            hits = sum(is_correct(row) for row in in_group)
            cells.append(f"{percent(hits, len(in_group))} ({hits}/{len(in_group)})")
        rows.append(cells)
    return table(["Grupa", *runs], rows)


def error_table(runs: dict[str, list[Row]]) -> str:
    kinds = [
        "zły dział",
        "niepotrzebnie na other@",
        "sprawa spoza działów trafiła do działu",
        "zabezpieczenie other@",
        "błąd API",
    ]
    rows = []
    for kind in kinds:
        cells = [kind]
        for results in runs.values():
            wrong = [row for row in results if not is_correct(row)]
            cells.append(str(sum(error_kind(row) == kind for row in wrong)))
        rows.append(cells)
    return table(["Rodzaj błędu", *runs], rows)


def invariant_table(runs: dict[str, list[Row]]) -> str:
    rows = []
    for model, results in runs.items():
        answered = [row for row in results if row["status"] == 200]
        cells = [model, percent(len(answered), len(results))]
        cells.append(percent(sum(row.get("mail_count") == 1 for row in answered), len(answered)))
        for name in INVARIANTS:
            cells.append(percent(sum(bool(row.get(name)) for row in answered), len(answered)))
        rows.append(cells)
    header = [
        "Model",
        "Odpowiedź 200",
        "Dokładnie jeden e-mail",
        "Adres z listy",
        "Adres zgodny z odpowiedzią API",
        "Poprawny Reply-To",
        "Zgodny X-Request-ID",
    ]
    return table(header, rows)


def confusion_table(results: list[Row]) -> str:
    counts = Counter((short(row["expected"]), short(row["routed_to"])) for row in results)
    rows = [
        [f"**{expected}**", *[str(counts.get((expected, routed), 0)) for routed in ORDER]]
        for expected in ORDER
    ]
    return table(["Oczekiwany \\ Wybrany", *ORDER], rows)


def error_list(results: list[Row]) -> str:
    rows = [
        [
            row["id"],
            row["split"],
            row["message"].replace("|", "/")[:90],
            short(row["expected"]),
            short(row["routed_to"]),
            error_kind(row),
        ]
        for row in results
        if not is_correct(row)
    ]
    return table(["Id", "Część", "Zgłoszenie", "Oczekiwany", "Wybrany", "Rodzaj"], rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=["test", "dev", "all"], default="test")
    parser.add_argument("--errors", help="wypisz błędy jednego modelu (nazwa pliku wyników)")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    runs = load(args.split)
    if args.errors:
        print(error_list(runs[args.errors]))
        return

    print(f"## Porównanie modeli (część: {args.split})\n\n{summary_table(runs)}")
    print(f"## Trafność w grupach zgłoszeń\n\n{group_table(runs)}")
    print(f"## Rodzaje błędów\n\n{error_table(runs)}")
    print(f"## Niezmienniki e-maila\n\n{invariant_table(runs)}")
    for model, results in runs.items():
        print(f"## Tabela pomyłek: {model}\n\n{confusion_table(results)}")


if __name__ == "__main__":
    main()
