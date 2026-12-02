"""Loopback pipeline CLI (spec loopback-pipeline).

Usage:
  uv run python scripts/loopback.py swcontrol
      Software-only shifted control. SIMULATED: no playback, no sensor, no microphone.
      Uses `say`, `afconvert` and `whisper-cli` only. Writes runs/loopback/*_sw_*/ and
      runs/loopback/sw_gate/<key>.json, and cache/loopback/.
  uv run python scripts/loopback.py controlled --surface "<text>"
      Real controlled run (task 7). Not implemented yet; refuses.
"""
import argparse
import sys

from vibrations import source as S
from vibrations import swcontrol as SW


def cmd_swcontrol(args) -> int:
    plan = SW.Plan(wpm=args.wpm)
    print("SIMULATED software-only control. No playback, no sensor, microphone: OFF.")
    print(f"Shift s = {plan.shift.s_hz():+.2f} Hz ({S.SHIFT_NOTE}; sweep "
          f"{plan.shift.sweep_run}, axis {plan.shift.axis}, band {plan.shift.f_lo:g}-"
          f"{plan.shift.f_hi:g} Hz)")
    o = SW.run_software_control(plan)
    print(f"\n[simulated] result on primary axis {o['primary_axis']}: {o['result']}; "
          f"rules {o['rules']}; not met {o['not_met']}")
    print(o["rule_note"])
    for e in o["exploratory"]:
        print(f"[simulated] {e['candidate']}: {e['label']}")
    print(f"saved runs/loopback/sw_gate/{o['gate_key']}.json")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Loopback pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("swcontrol")
    p.add_argument("--wpm", type=int, default=170)
    p = sub.add_parser("controlled")
    p.add_argument("--surface", required=True)
    args = ap.parse_args()
    if args.cmd == "swcontrol":
        return cmd_swcontrol(args)
    print("controlled run is task 7 and is not implemented yet; nothing played.",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
