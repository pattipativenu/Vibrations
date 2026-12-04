"""Loopback pipeline CLI (spec loopback-pipeline).

Usage:
  uv run python scripts/loopback.py swcontrol
      Software-only shifted control. SIMULATED: no playback, no sensor, no microphone.
      Uses `say`, `afconvert` and `whisper-cli` only. Writes runs/loopback/*_sw_*/ and
      runs/loopback/sw_gate/<key>.json, and cache/loopback/.
  uv run python scripts/loopback.py freeze <calibration_dir>
      Compute only. Estimates and saves <calibration_dir>/frozen_h.npz and reports lags,
      coherence per 1 Hz bin and the share of bins with C >= 0.5. Plays nothing.
  uv run python scripts/loopback.py calibrate --surface "<pinned text>" --i-am-hands-off
  uv run python scripts/loopback.py wiener-run --surface "<pinned text>" --calibration-dir <dir> --i-am-hands-off
      Wiener-inverse experiment (spec wiener-inverse-run). Both play and are run by the user only;
      both support --dry-run and refuse a surface that differs from the Previous_Real_Run's text.
  uv run python scripts/loopback.py controlled --surface "desk, lid open, on its feet" --i-am-hands-off
      Real controlled run: plays audio for about 8 minutes and is the decision test. Run by the
      user only (requires --i-am-hands-off). Refuses a placeholder surface such as "<text>".
  uv run python scripts/loopback.py controlled --surface "..." --dry-run
      Prints the plan (gate, previous run, changed variables, device, files) and plays nothing.
  uv run python scripts/loopback.py demo --calibration-dir <dir> [--text "<sentence>"] [--wpm 170]
                                         [--silent] [--dry-run]
      Demo, exploratory, not pre-registered. Run by the user only. Checks whisper.cpp, models,
      calibration, speakers and volume first, then prompts for a sentence of at most 20 words
      (live counter). Enter is the hands-off consent: it plays the sentence at 40x (minutes),
      records the accelerometer and transcribes z_mageq_sc. Writes runs/demo/<ts>/ only.
      --silent adds a silent control capture. --dry-run prints the plan and plays nothing.
"""
import argparse
import sys

from vibrations import calibration as CAL
from vibrations import controlled as C
from vibrations import demo as D
from vibrations import transcribe as T
from vibrations import runs as RN
from vibrations import source as S
from vibrations import swcontrol as SW
from vibrations import tone_response as tr


def cmd_controlled(args) -> int:
    if not args.i_am_hands_off and not args.dry_run:
        print("This plays audio and captures for about 8 minutes and is the decision test.\n"
              "Set Do Not Disturb, stay hands off, then pass --i-am-hands-off to start.\n"
              "Or use --dry-run to print the plan without playing.",
              file=sys.stderr)
        return 5
    why = RN.placeholder_surface(args.surface)
    if why:
        print(f"plan refused: surface and placement description {why}; "
              "describe the real surface and placement", file=sys.stderr)
        return 2
    try:
        plan = C.build_plan(args.surface, SW.Plan(wpm=args.wpm))
    except RN.PlanRefused as e:
        print(f"plan refused: {e}", file=sys.stderr)
        return 2
    if args.dry_run:
        return _print_dry_run(plan)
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


def _print_dry_run(plan) -> int:
    """Print what a controlled run would do. No play, no volume change, no Hardware."""
    from vibrations import source as S
    from vibrations import swcontrol as SW_
    print("DRY RUN: nothing is played, the volume is not touched, no Hardware is built.")
    try:
        ok, key = SW_.gate_ok(plan.sw)
        print(f"software-control gate: {'OPEN (signal observed)' if ok else 'CLOSED'}  key={key}")
    except Exception as e:  # gate lookup reads files only
        print(f"software-control gate: error reading outcome: {e}")
    print(f"previous real run: {plan.previous_run}")
    for n in plan.previous_notes:
        print(f"  note: {n}")
    ch = plan.change
    print(f"Run_Variables counted as changed: {ch['changed_variables'] or 'none'}")
    print(f"change groups: {ch['groups']}")
    print(f"provenance of s (not counted): {ch['provenance_of_s'] or 'none'}")
    print(f"uncounted (unknown -> value): {ch['uncounted_changes'] or 'none'}")
    print(f"one-variable caveat: {ch['one_variable_caveat']}")
    print(f"check_one_variable: PASSES ({len(ch['groups'])} counted change group(s))")
    rv = plan.run_variables
    print(f"shift s = {rv.s_hz:+.2f} Hz; playback band-limit {rv.playback_bandlimit} Hz; "
          f"band {rv.f_lo:g}-{rv.f_hi:g} Hz; speech {rv.speech_lo:g}-{rv.speech_hi:g} Hz; "
          f"factor {rv.factor}; peak {rv.peak}; volume {rv.volume}; surface {rv.surface!r}")
    try:
        st = __import__("vibrations.tone_response", fromlist=["audio_state"]).audio_state()
        print(f"output device now: {st['device']} (Transport {st.get('transport')}), "
              f"volume {st['volume']}, muted {st['muted']}")
    except Exception as e:
        print(f"output device: could not read ({e})")
    print("files it would write: runs/loopback/<ts>_{silent1,A1,A2,silent2,B}/ "
          "(manifest.json, sensor.csv, recon/*.wav) and a controlled_summary run dir")
    return 0


def cmd_wiener_precheck(args) -> int:
    from vibrations import wiener_precheck as WP
    print("SIMULATED software precheck. No playback, no sensor, microphone: OFF.")
    out = WP.run_precheck()
    print(f"\ngating SNR {out['snr_db']:+g} dB: {'PASS' if out['passed'] else 'FAIL'}")
    print(f"rules {out['rules']}; not met {out['not_met']}; "
          f"negative control met rules={out['negative_control_met_rules']}")
    print(f"label: {out['label']}")
    print(f"sweep (non-gating): {out.get('sweep')}")
    print(f"saved: {out['gate_file']}")
    return 0 if out["passed"] else 3


def cmd_confirmatory_precheck(args) -> int:
    """Software-only C/D z_mageq_sc code-path precheck. Plays nothing; no sensor, no microphone."""
    from vibrations import confirmatory as CF
    print("SIMULATED software precheck. No playback, no sensor, microphone: OFF.")
    try:
        rep = CF.check_no_overlap()
    except RN.PlanRefused as e:
        print(f"plan refused: {e}", file=sys.stderr)
        return 2
    print("content-word sets and pairwise overlaps (all must be empty):")
    for k, v in rep["content"].items():
        print(f"  {k}: {v}")
    for k, v in rep["pairs"].items():
        print(f"  {k}: {v}")
    out = CF.run_cd_precheck()
    print(f"\nlabel: {CF.CD_PRECHECK_LABEL}")
    print(f"unflipped hard gate: {'PASS' if out['passed'] else 'FAIL'}; rules {out['rules']}; "
          f"negative control met rules={out['negative_control_met_rules']}")
    fl = out["flipped"]
    print(f"flipped case (reported only): {fl['result']}; rules {fl['rules']}; share of bins with "
          f"C >= 0.5: {fl['frozen_share']['n']}/{fl['frozen_share']['total']} with Frozen_H, "
          f"{fl['sc_share']['n']}/{fl['sc_share']['total']} with H_sc")
    print(f"saved: {out['gate_file']}")
    if not out["passed"]:
        return 3
    if out.get("stop_before_calibration"):
        print("STOP: the flipped case did not meet the rules. Report these numbers; do not tune "
              "anything to make it pass, and do not calibrate.")
        return 4
    return 0
def cmd_freeze(args) -> int:
    from vibrations import freeze as FZ
    print("COMPUTE ONLY. No playback, no sensor, no hardware.")
    return FZ.run_freeze(args.calibration_dir)
def _wiener_refusals(args) -> int | None:
    """Shared by calibrate and wiener-run: hands-off flag, placeholder surface."""
    if not args.i_am_hands_off and not args.dry_run:
        print("This plays audio and captures, and is run by the user only.\n"
              "Set Do Not Disturb, stay hands off, then pass --i-am-hands-off to start.\n"
              "Or use --dry-run to print the plan without playing.", file=sys.stderr)
        return 5
    why = RN.placeholder_surface(args.surface)
    if why:
        print(f"plan refused: surface and placement description {why}; "
              "describe the real surface and placement", file=sys.stderr)
        return 2
    return None
def cmd_calibrate(args) -> int:
    from vibrations import calibration as CAL
    from vibrations import wiener_precheck as WP
    from vibrations import wiener_run as WR
    rc = _wiener_refusals(args)
    if rc is not None:
        return rc
    try:
        WR.check_surface_is_pinned(args.surface)
    except RN.PlanRefused as e:
        print(f"plan refused: {e}", file=sys.stderr)
        return 2
    ok, why = WP.precheck_ok()
    if args.dry_run:
        total = (CAL.COUNTDOWN_S + CAL.BASELINE_S + CAL.SILENT_S
                 + CAL.N_REPEATS * (CAL.LEAD_S + CAL.DUR_S + CAL.TAIL_S))
        print("DRY RUN: nothing is played, no sensor, no Hardware.")
        print(f"surface: {args.surface}")
        print(f"software precheck: {'saved pass ' + str(why) if ok else 'MISSING: ' + str(why)}")
        print(f"plan: countdown {CAL.COUNTDOWN_S:g} s, baseline {CAL.BASELINE_S:g} s, silent segment "
              f"{CAL.SILENT_S:g} s with no playback, then {CAL.N_REPEATS} x (lead {CAL.LEAD_S:g} s, "
              f"chirp {CAL.F0:g}-{CAL.F1:g} Hz {CAL.DUR_S:g} s, tail {CAL.TAIL_S:g} s); "
              f"about {total:.0f} s in total")
        print(f"volume {CAL.VOLUME}, peak {S.PLAYBACK_PEAK}; chirp played with afplay")
        print("files it would write: runs/loopback/<ts>_calibration/ (manifest.json, sensor.csv, "
              "chirp.wav). Next step (compute only): freeze <that directory>")
        return 0
    if not ok:
        print(f"REFUSED: no saved software-precheck pass ({why})", file=sys.stderr)
        return 3
    hw = tr.Hardware()
    try:
        rd = CAL.run_calibration(hw, args.surface, precheck_ok=WP.precheck_ok)
    except (CAL.PrecheckMissing, RN.PlanRefused) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 3
    except (tr.PreconditionError, tr.SensorMissing, tr.SensorDataError) as e:
        print(f"aborted: {type(e).__name__}: {e}", file=sys.stderr)
        return 4
    m = RN.read_manifest(rd)
    print(f"calibration {m['status']}: {rd}")
    if m["status"] != RN.STATUS_COMPLETE:
        print(f"not usable: {m.get('status_reason')}", file=sys.stderr)
        return 4
    print(f"next (compute only): uv run python scripts/loopback.py freeze {rd}")
    return 0
def cmd_wiener_run(args) -> int:
    from vibrations import wiener_precheck as WP
    from vibrations import wiener_run as WR
    rc = _wiener_refusals(args)
    if rc is not None:
        return rc
    if not args.calibration_dir:
        print("plan refused: --calibration-dir is required", file=sys.stderr)
        return 2
    try:
        plan = WR.build_wiener_plan(args.surface, args.calibration_dir, SW.Plan(wpm=args.wpm),
                                    precheck_ok=WP.precheck_ok)
    except CAL.PrecheckMissing as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 3
    except RN.PlanRefused as e:
        print(f"plan refused: {e}", file=sys.stderr)
        return 2
    if args.dry_run:
        print("\n".join(WR.dry_run_lines(plan)))
        return 0
    try:
        out = WR.run_wiener(plan)
    except C.GateClosed as e:
        print(f"REFUSED (software-control gate): {e}. Run `swcontrol` first.", file=sys.stderr)
        return 3
    except (WR.PreregViolation, CAL.PrecheckMissing, RN.PlanRefused) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    except (tr.PreconditionError, tr.SensorMissing, tr.SensorDataError) as e:
        print(f"aborted before/with no result: {type(e).__name__}: {e}", file=sys.stderr)
        return 4
    print(f"summary: {out['summary_dir']}")
    return 0
def cmd_confirmatory_run(args) -> int:
    from vibrations import confirmatory as CF
    rc = _wiener_refusals(args)
    if rc is not None:
        return rc
    if not args.calibration_dir:
        print("plan refused: --calibration-dir is required", file=sys.stderr)
        return 2
    if not args.previous_session:
        print("plan refused: --previous-session is required", file=sys.stderr)
        return 2
    sw = SW.Plan(wpm=args.wpm, sentences=(("C", CF.SENTENCES["C"]), ("D", CF.SENTENCES["D"])))
    try:
        plan = CF.build_confirmatory_plan(args.surface, args.calibration_dir,
                                          args.previous_session, sw=sw,
                                          build_played=not args.dry_run)
    except CAL.PrecheckMissing as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 3
    except RN.PlanRefused as e:
        print(f"plan refused: {e}", file=sys.stderr)
        return 2
    if args.dry_run:
        print("\n".join(CF.dry_run_lines(plan)))
        return 0
    try:
        out = CF.run_confirmatory(plan)
    except (CF.PreregViolation, CAL.PrecheckMissing, RN.PlanRefused) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    except (tr.PreconditionError, tr.SensorMissing, tr.SensorDataError) as e:
        print(f"aborted before/with no result: {type(e).__name__}: {e}", file=sys.stderr)
        return 4
    print(f"result on {out['primary_axis']}: {out['result']}; strong_signal="
          f"{out.get('strong_signal')}")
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


def cmd_demo(args, stdin=None) -> int:
    """Checks, then prompt, then run. Exit 0 done, 1 cancelled, 2 text refused, 3 checks
    failed before the prompt, 4 aborted during the run, 130 interrupted during the run."""
    stdin = stdin if stdin is not None else sys.stdin
    if args.dry_run:
        print("\n".join(D.dry_run_lines(args.calibration_dir, args.text, args.wpm, args.silent)))
        return 0
    text = None
    if args.text is not None:
        try:
            text = D.check_text(args.text)
        except S.TextRejected as e:
            print(f"refused: {e}; nothing was played", file=sys.stderr)
            return 2
    try:
        hw = tr.Hardware()
        prep = D.preflight(args.calibration_dir, hw)
    except (D.DemoRefused, tr.PreconditionError, tr.SensorMissing) as e:
        print(f"REFUSED before the prompt: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    print("\n".join(D.consent_lines(prep, args.silent, text)))
    try:
        if text is None:
            text = D.read_sentence(stdin, sys.stdout)
        elif stdin.readline() == "":
            raise EOFError("no Enter")
    except S.TextRejected as e:
        print(f"refused: {e}; nothing was played", file=sys.stderr)
        return 2
    except (KeyboardInterrupt, EOFError):
        print("cancelled; nothing was played", file=sys.stderr)
        return 1
    try:
        # LIVE-DISPLAY BEGIN
        live = getattr(args, "live_view", "raw") if getattr(args, "live", False) else None
        if live and not sys.stdout.isatty():
            print("live display off: stdout is not a terminal", file=sys.stderr)
            live = None
        # LIVE-DISPLAY END
        out = D.run_demo(prep, text, args.wpm, args.silent, hw,
                         live=live)  # LIVE-DISPLAY: live=None when --live is absent
    except S.TextRejected as e:
        print(f"refused: {e}; nothing was played", file=sys.stderr)
        return 2
    except (D.DemoRefused, T.WhisperMissing, tr.PreconditionError, tr.SensorMissing,
            tr.SensorDataError) as e:
        print(f"aborted: {type(e).__name__}: {e}", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        print("interrupted: volume restored; the partial run is kept and marked incomplete",
              file=sys.stderr)
        return 130
    print(f"\n[{out['label']}]")
    print(f"typed:      {text}")
    print(f"transcript: {out['transcript']!r}  (raw, {D.PRIMARY}, VAD on)")
    print(f"WER raw {out['wer']['own_raw']:.3f}, normalized {out['wer']['own_norm']:.3f}")
    if out.get("silent"):
        print(f"silent control: {out['silent']['words']} words, {out['silent']['transcript']!r}")
    print(f"run folder: {out['run_dir']}")
    # LIVE-DISPLAY BEGIN
    L = out.get("live")
    if L:
        print(f"sensor (speech capture): {L['n']} samples, {L['duration_s']:.2f} s")
        for r in L["first"]:
            print("  first  t_s %.9f  x %+.8f  y %+.8f  z %+.8f g" % tuple(r))
        for r in L["last"]:
            print("  last   t_s %.9f  x %+.8f  y %+.8f  z %+.8f g" % tuple(r))
        print(f"live display: {L['frames']} frames, max {L['frame_ms_max']:.1f} ms per frame"
              + (f"; stopped early: {L['error']}" if L["error"] else ""))
    # LIVE-DISPLAY END
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Loopback pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("wiener-precheck")
    sub.add_parser("confirmatory-precheck")
    p = sub.add_parser("freeze")
    p.add_argument("calibration_dir")
    for name in ("calibrate", "wiener-run", "confirmatory-run"):
        p = sub.add_parser(name)
        p.add_argument("--surface", required=True)
        p.add_argument("--wpm", type=int, default=170)
        p.add_argument("--i-am-hands-off", action="store_true",
                       help="required to start playback: confirms Do Not Disturb and hands off")
        p.add_argument("--dry-run", action="store_true",
                       help="print the plan and play nothing (no volume change, no Hardware)")
        if name in ("wiener-run", "confirmatory-run"):
            p.add_argument("--calibration-dir", required=True)
        if name == "confirmatory-run":
            p.add_argument("--previous-session", required=True)
    p = sub.add_parser("swcontrol")
    p.add_argument("--wpm", type=int, default=170)
    p = sub.add_parser("controlled")
    p.add_argument("--surface", required=True)
    p.add_argument("--wpm", type=int, default=170)
    p.add_argument("--i-am-hands-off", action="store_true",
                   help="required to start playback: confirms Do Not Disturb and hands off")
    p.add_argument("--dry-run", action="store_true",
                   help="print the plan and play nothing (no volume change, no Hardware)")
    p = sub.add_parser("demo", help="demo, exploratory, not pre-registered; plays audio")
    p.add_argument("--text", default=None, help=f"sentence of at most {D.MAX_WORDS} words; "
                   "without it the sentence is typed at a prompt with a live word counter")
    p.add_argument("--calibration-dir", required=True)
    p.add_argument("--wpm", type=int, default=170)
    p.add_argument("--silent", action="store_true", help="add a silent control capture")
    p.add_argument("--dry-run", action="store_true",
                   help="print the plan and play nothing (no volume change, no Hardware)")
    # LIVE-DISPLAY BEGIN
    p.add_argument("--live", action="store_true",
                   help="post-hoc and exploratory: show X/Y/Z for the last 5 s while the audio "
                        "plays; display only, not saved; off by default")
    p.add_argument("--live-view", choices=("raw", "band"), default="raw",
                   help="with --live: raw (autoscaled) or band (FILTERED 81.25-148.75 Hz |x|)")
    # LIVE-DISPLAY END
    args = ap.parse_args()
    if args.cmd == "demo":
        return cmd_demo(args)
    if args.cmd == "confirmatory-precheck":
        return cmd_confirmatory_precheck(args)
    if args.cmd == "wiener-precheck":
        return cmd_wiener_precheck(args)
    if args.cmd == "freeze":
        return cmd_freeze(args)
    if args.cmd == "calibrate":
        return cmd_calibrate(args)
    if args.cmd == "wiener-run":
        return cmd_wiener_run(args)
    if args.cmd == "confirmatory-run":
        return cmd_confirmatory_run(args)
    if args.cmd == "swcontrol":
        return cmd_swcontrol(args)
    if args.cmd == "controlled":
        return cmd_controlled(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
