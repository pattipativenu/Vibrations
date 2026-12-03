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

from vibrations import controlled as C
from vibrations import runs as RN
from vibrations import source as S
from vibrations import swcontrol as SW
from vibrations import tone_response as tr


def cmd_controlled(args) -> int:
    if not args.i_am_hands_off:
        print("This plays audio and captures for about 8 minutes and is the decision test.\n"
              "Set Do Not Disturb, stay hands off, then pass --i-am-hands-off to start.",
              file=sys.stderr)
        return 5
    try:
        plan = C.build_plan(args.surface, SW.Plan(wpm=args.wpm))
    except RN.PlanRefused as e:
        print(f"plan refused: {e}", file=sys.stderr)
        return 2
    print(f"previous real run: {plan.previous_run}")
    print(f"change vs previous: {plan.change['one_variable_caveat']}")
    for n in plan.previous_notes:
        print(f"  note: {n}")
    try:
        out = C.run_controlled(plan)
    except C.GateClosed as e:
        print(f"REFUSED (software-control gate): {e}. Run `swcontrol` first.", file=sys.stderr)
        return 3
    except (tr.PreconditionError, tr.SensorMissing, tr.SensorDataError, RN.PlanRefused) as e:
        print(f"aborted before/with no result: {type(e).__name__}: {e}", file=sys.stderr)
        return 4
    print(f"\nresult on {out['primary_axis']}: {out['result']}")
    if out["result"] not in ("not evaluated",):
        print(f"rules {out['rules']}; not met {out['not_met']}")
        print(f"A1/A2 repeat-agreement (normalized WER, no threshold): "
              f"{out['repeat_agreement_a1_a2_norm_wer']}")
    print(f"scope: {out['scope']}")
    if "limits" in out:
        print(f"limits: {out['limits']}")
    print(f"summary: {out['summary_dir']}")
    return 0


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
    p.add_argument("--wpm", type=int, default=170)
    p.add_argument("--i-am-hands-off", action="store_true",
                   help="required to start playback: confirms Do Not Disturb and hands off")
    args = ap.parse_args()
    if args.cmd == "swcontrol":
        return cmd_swcontrol(args)
    if args.cmd == "controlled":
        return cmd_controlled(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
