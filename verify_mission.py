#!/usr/bin/env python3
"""
OrbitForge engineering verification from the command line (no Streamlit needed).

    python verify_mission.py --list
    python verify_mission.py --scenario V2 --format markdown
    python verify_mission.py --facts my_mission.json --format html --out report.html
    python verify_mission.py --facts my_mission.json --format json --no-inference

``--facts`` is a JSON object {parameter: value}. Parameters you do not list are NOT DECLARED; they are reported as
missing requirements and are never filled in. Exit status: 0 = no FAIL, 1 = at least one FAIL, 2 = usage / input error.
The exit status reports the software run, not a spacecraft verdict, and is meant for scripting only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from expert_system.verification import run_verification  # noqa: E402
from expert_system.verification.render import to_html, to_markdown  # noqa: E402
from expert_system.verification.report import build_assessment  # noqa: E402
from expert_system.verification_scenarios import VERIFICATION_SCENARIOS  # noqa: E402


def _find_scenario(token: str) -> Optional[str]:
    token = token.strip().lower()
    for name in VERIFICATION_SCENARIOS:
        if name.lower() == token or name.split()[0].lower() == token:
            return name
    return None


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Run the OrbitForge engineering verification layer.")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--scenario", help="demo scenario id or full name (see --list)")
    src.add_argument("--facts", help="JSON file with declared parameters")
    ap.add_argument("--list", action="store_true", help="list the demo scenarios and exit")
    ap.add_argument("--format", choices=("markdown", "html", "json", "summary"), default="summary")
    ap.add_argument("--out", help="write the report to this file instead of stdout")
    ap.add_argument("--no-inference", action="store_true", help="do not run the production rules before verification")
    args = ap.parse_args(argv)

    if args.list:
        for name, sc in VERIFICATION_SCENARIOS.items():
            print(f"{name}\n    {sc['description']}")
        return 0
    if args.scenario:
        name = _find_scenario(args.scenario)
        if name is None:
            print(f"unknown scenario '{args.scenario}'; use --list", file=sys.stderr)
            return 2
        facts, label = dict(VERIFICATION_SCENARIOS[name]["facts"]), name
    elif args.facts:
        try:
            facts = json.loads(Path(args.facts).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"cannot read facts file: {exc}", file=sys.stderr)
            return 2
        if not isinstance(facts, dict):
            print("facts file must contain a JSON object {parameter: value}", file=sys.stderr)
            return 2
        label = Path(args.facts).stem
    else:
        ap.error("give --scenario, --facts or --list")
        return 2

    eng, report = run_verification(facts, run_inference=not args.no_inference)
    assessment = build_assessment(eng.working_memory, report, title=f"Preliminary Mission Engineering Assessment - {label}")

    if args.format == "html":
        text = to_html(assessment)
    elif args.format == "markdown":
        text = to_markdown(assessment)
    elif args.format == "json":
        text = json.dumps(assessment.to_dict(), indent=2, default=str)
    else:
        text = (f"{label}\n  overall: {report.overall_assessment}\n  " + "  ".join(f"{k}: {v}" for k, v in report.counts.items()) +
                f"\n  evaluated {report.evaluated_count} of {report.applicable_count} applicable checks; "
                f"{len(report.missing_requirements)} missing requirement(s); {len(report.input_issues)} invalid input(s)\n"
                "  (preliminary consistency screening - not a certification or flight-readiness statement)")
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 1 if report.counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
