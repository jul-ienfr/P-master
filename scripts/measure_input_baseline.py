"""Mesure de la chaîne d'injection, palier par palier (spec 021, Phase 7).

Le but n'est pas de comparer des chiffres abstraits mais de **montrer l'écart
réel** entre piloter chaque pas depuis Python (palier 1), envoyer un lot
(palier 2) et faire rejouer le geste par la carte (palier 4). Le palier 4
n'exige pas de matériel : ``FirmwareSim`` rejoue la macro sur son horloge
virtuelle, ce qui isole exactement la même propriété (cadence et latence de
rejeu) sans carte.

Usage :

    python scripts/measure_input_baseline.py            # mesure réelle
    python scripts/measure_input_baseline.py --dry-run  # sans toucher au bureau
    python scripts/measure_input_baseline.py --json evidence/input_baseline.json

Attention : sans ``--dry-run``, le script déplace réellement la souris et
frappe des touches. Il faut une fenêtre sans conséquence et une machine
dédiée. Il ne clique jamais.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.bot.input import protocol as proto
from tools.hid_sim import FirmwareSim

POINTS = [(100 + index * 20, 200 + index * 5) for index in range(60)]  # 60 pas


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return round(float(ordered[index]), 3)


def _summary(name: str, durations_ms: list[float], calls: int) -> dict:
    return {
        "palier": name,
        "appels_systeme_par_courbe": calls,
        "duree_mediane_ms": _percentile(durations_ms, 0.5),
        "duree_p95_ms": _percentile(durations_ms, 0.95),
        "jitter_p95_ms": round(
            _percentile(
                [abs(value - statistics.median(durations_ms)) for value in durations_ms], 0.95
            ),
            3,
        )
        if durations_ms
        else 0.0,
    }


def measure_palier1(dry_run: bool) -> dict:
    """Palier 1 : un appel système + un sleep par pas (comportement historique)."""
    durations = []
    calls = 0
    for _ in range(5):
        start = time.perf_counter()
        for x, y in POINTS:
            if not dry_run:
                try:
                    import win32api

                    win32api.SetCursorPos((x, y))
                except Exception:
                    pass
            time.sleep(1 / 60)
            calls += 1
        durations.append((time.perf_counter() - start) * 1000.0)
    return _summary("win32 (1 appel/pas + sleep)", durations, calls // 5)


def measure_palier2(dry_run: bool) -> dict:
    """Palier 2 : SendInput reçoit la courbe en un seul lot."""
    durations = []
    calls = 1
    for _ in range(5):
        start = time.perf_counter()
        if not dry_run:
            try:
                from src.bot.input.backends.sendinput import SendInputBackend

                backend = SendInputBackend()
                import asyncio

                asyncio.run(backend.move_batch(POINTS))
            except Exception:
                pass
        durations.append((time.perf_counter() - start) * 1000.0)
    return _summary("sendinput (1 lot/courbe)", durations, calls)


def measure_palier4() -> dict:
    """Palier 4 : la carte rejoue la macro ; ici le simulateur d'horloge."""
    sim = FirmwareSim(heartbeat_ms=10_000)
    sim.receive_frame(proto.Frame(proto.TYPE_PING, 1))
    macro = proto.Macro()
    for index, (x, y) in enumerate(POINTS):
        hid_x = int(x * 32767 / 1920)
        hid_y = int(y * 32767 / 1080)
        macro.move_abs(0 if index == 0 else 16, hid_x, hid_y)
    sim.receive_frame(proto.Frame(proto.TYPE_MACRO, 2, macro.encode()))
    durations = []
    for _ in range(5):
        sim._pending.clear()
        sim.state.macro_late_ms.clear()
        sim.receive_frame(proto.Frame(proto.TYPE_MACRO, 3, macro.encode()))
        start = time.perf_counter()
        sim.advance(macro.duration_ms + 50)
        durations.append((time.perf_counter() - start) * 1000.0)
    stats = sim.stats()
    return {
        "palier": "hid (macro rejouee par la carte)",
        "appels_systeme_par_courbe": 1,
        "duree_mediane_ms": _percentile(durations, 0.5),
        "duree_p95_ms": _percentile(durations, 0.95),
        "jitter_p95_ms": stats["macro_late_p95_ms"],
        "note": "horloge virtuelle du simulateur : mesure la logique de rejeu, pas le materiel",
    }


def _compare(payload: dict) -> dict:
    """Écarts de chaque palier au palier 1, sur la même exécution (spec 021 T016).

    Le palier 1 est la référence : le comportement historique, un appel système
    et un sleep par pas. Les écarts portent sur les chiffres de *cette*
    exécution, jamais sur une base figée antérieure.
    """
    mesures = {entry["palier"]: entry for entry in payload["mesures"]}
    reference = next((entry for name, entry in mesures.items() if name.startswith("win32")), None)
    if reference is None:
        return {"erreur": "palier 1 absent des mesures"}

    ref_calls = reference["appels_systeme_par_courbe"] or 1
    ref_median = reference["duree_mediane_ms"] or 0.0

    ecarts = []
    for name, entry in mesures.items():
        if entry is reference:
            continue
        calls = entry["appels_systeme_par_courbe"]
        median = entry["duree_mediane_ms"]
        ecarts.append(
            {
                "palier": name,
                "appels_par_courbe": calls,
                "facteur_appels": round(calls / ref_calls, 4),
                "appels_en_moins_pct": round(100.0 * (1 - calls / ref_calls), 2),
                "duree_mediane_ms": median,
                "facteur_duree": round(median / ref_median, 4) if ref_median else None,
            }
        )
    return {
        "reference": reference["palier"],
        "dry_run": payload["dry_run"],
        "ecarts": ecarts,
        "note": (
            "mesure simulee (--dry-run) : la duree du palier 1 est un sleep, pas un "
            "cout de pilote. Relancer sans --dry-run sur une machine dediee pour des "
            "chiffres opposables."
            if payload["dry_run"]
            else "mesure reelle sur cette machine"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="ne pas toucher au bureau")
    parser.add_argument("--json", type=Path, default=None, help="fichier de sortie")
    parser.add_argument(
        "--compare",
        action="store_true",
        help="calculer les écarts au palier 1 (écrit evidence/input_comparison_<date>.json)",
    )
    args = parser.parse_args()

    results = [
        measure_palier1(args.dry_run),
        measure_palier2(args.dry_run),
        measure_palier4(),
    ]
    payload = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dry_run": args.dry_run,
        "mesures": results,
    }
    if args.compare:
        payload["comparaison"] = _compare(payload)
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    elif args.compare:
        out = ROOT / "evidence" / f"input_comparison_{time.strftime('%Y-%m-%d')}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\necart ecrit: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
