# Confirmatory session report, 2026-12-03 (generated)

Generated read-only from `runs/loopback/20261203_195129_320835_confirmatory_summary/manifest.json` (sha256 `3e3580c307e8583f1901969c38cc2ba4669145852ae671cc5e517de693c04c24`).
Nothing in the run directory was modified. The generator script is reproduced at the end.

## Result

- Label: **real, confirmatory on held-out C/D text**
- Session type: `confirmatory-held-out`; primary axis: `z_mageq_sc`
- Pre-registered result (Signal_Rules (a)(b)(c) on VAD-on z_mageq_sc): **signal observed**
- Rules: {'a': True, 'b': True, 'c': True}; not met: []
- Strong-signal tier (own normalized WER <= 0.5 on at least 2 of C1, C2, D): **True**
- C1/C2 repeat agreement (normalized WER, no threshold): 0.182
- Manifest status: `complete`, created `20261203_195129_320835`

## Primary candidate per capture (z_mageq_sc)

| Capture | VAD segments | Own WER raw / norm | Other WER raw / norm | Silent words | Transcript |
|---|---|---|---|---|---|
| silent1 | 0 | - | - | 0 | (empty) |
| C1 | 1 | 0.400 / 0.200 | 1.222 / 1.222 | - | `The copper lanterns glowed beside Quiet Garden after the evening rain.` |
| C2 | 1 | 0.100 / 0.100 | 1.111 / 1.111 | - | `The lanterns glowed beside quiet gardens after the evening rain.` |
| silent2 | 0 | - | - | 0 | (empty) |
| D | 1 | 0.556 / 0.333 | 1.000 / 1.000 | - | `Three Silver Kites circled above distant river zones.` |

Mean own normalized WER: 0.211

## Exploratory candidates (never change the verdict)

| Candidate | Label | Meets rules | Lower mean own WER than primary |
|---|---|---|---|
| z_mageq | exploratory only | True | False |
| z_mageq_sc_despike | exploratory only | True | True |
| z_wiener_sc | exploratory only | True | True |

Candidates not listed here (Wiener z, z_prev, z_fixedlag, x, y, pc1) met neither condition.

## Diagnostics

- z_mageq_sc gain (H_sc): min +0.0 dB, max +20.0 dB, 41 of 67 bins at the +20 dB cap
- z_mageq gain (original Frozen_H): 46 of 67 bins at the cap
- Calibration created `20261203_192909_411943`, 715 s after the C/D precheck pass `20261203_191714_164846`
- Held-out content-word overlaps (all must be empty): {'C|D': [], 'C|A': [], 'C|B': [], 'D|A': [], 'D|B': []}

## Capture directories

- silent1: `runs/loopback/20261203_193439_024935_silent1`
- C1: `runs/loopback/20261203_193803_240017_C1`
- C2: `runs/loopback/20261203_194134_868633_C2`
- silent2: `runs/loopback/20261203_194505_674702_silent2`
- D: `runs/loopback/20261203_194828_903355_D`

## Disclosures (as recorded)

- Against the completed 20261203 Wiener session, the formal RunVariables change only the primary reconstruction from the coherence-gated Wiener z to z_mageq. This confirmatory session also uses held-out C/D source text and a fresh required calibration; it is therefore not a one-variable causal comparison across sessions. The surface text is identical to the prior session's recorded text; placement beyond that text was not logged, so unchanged placement is the user's statement, UNVERIFIED.
- The sign-consistent rule (z_mageq_sc) was chosen from diagnostics of already-seen data. On the 20261203 calibration, repeat 5 had a positive matched-filter sign while repeats 1-4 were negative; the rule moves repeat 5 from +209 to +213 samples, and the share of 1 Hz bins with C >= 0.5 is 14/67 with Frozen_H, 60/67 with H_sc (recomputed read-only from the saved calibration). The z_mageq_sc transcripts on the saved 20261203 A/B captures were also seen before adoption (WER as reported by a separate read-only audit, not reproduced here: A1 0.625, A2 0.25, B 0.0) and informed the choice to make z_mageq_sc the primary. It was not chosen from any C/D transcript; no C/D data existed when it was fixed.

## Report text (as recorded)

```
[real, confirmatory on held-out C/D text] confirmatory session, primary axis z_mageq_sc
result on z_mageq_sc (pre-registered Signal_Rules (a)(b)(c)): signal observed
one-variable statement: only reconstruction changed.
Against the completed 20261203 Wiener session, the formal RunVariables change only the primary reconstruction from the coherence-gated Wiener z to z_mageq. This confirmatory session also uses held-out C/D source text and a fresh required calibration; it is therefore not a one-variable causal comparison across sessions. The surface text is identical to the prior session's recorded text; placement beyond that text was not logged, so unchanged placement is the user's statement, UNVERIFIED.
The sign-consistent rule (z_mageq_sc) was chosen from diagnostics of already-seen data. On the 20261203 calibration, repeat 5 had a positive matched-filter sign while repeats 1-4 were negative; the rule moves repeat 5 from +209 to +213 samples, and the share of 1 Hz bins with C >= 0.5 is 14/67 with Frozen_H, 60/67 with H_sc (recomputed read-only from the saved calibration). The z_mageq_sc transcripts on the saved 20261203 A/B captures were also seen before adoption (WER as reported by a separate read-only audit, not reproduced here: A1 0.625, A2 0.25, B 0.0) and informed the choice to make z_mageq_sc the primary. It was not chosen from any C/D transcript; no C/D data existed when it was fixed.
held-out content-word overlaps (all empty): {'C|D': [], 'C|A': [], 'C|B': [], 'D|A': [], 'D|B': []}
strong signal tier (own normalized WER <= 0.5 on at least 2 of C1, C2, D): True
z_mageq_sc per capture (primary; only this decides the verdict):
  [real] silent1: words 0, vad 0, ''
  [real] C1: own norm WER 0.200 vs other 1.222, vad 1, 'The copper lanterns glowed beside Quiet Garden after the evening rain.'
  [real] C2: own norm WER 0.100 vs other 1.111, vad 1, 'The lanterns glowed beside quiet gardens after the evening rain.'
  [real] silent2: words 0, vad 0, ''
  [real] D: own norm WER 0.333 vs other 1.000, vad 1, 'Three Silver Kites circled above distant river zones.'
C1/C2 repeat agreement (normalized WER, no threshold): 0.18181818181818182
z_mageq gain over the band: min +0.0 dB, max +20.0 dB, 41 of 67 bins at the +20 dB cap
Exploratory candidates reported beside the verdict: z_mageq (original |Frozen_H|), z_mageq_sc_despike, z_wiener_sc, Wiener z, z_prev, z_fixedlag, x, y and pc1. None changes the verdict.
A signal-observed result here, including the strong-signal tier, supports but does not prove a general method. This is one session on one MacBook Air M4, bed and fan not varied.
The pinned controlled 40x verdict and the 20261203 Wiener z verdict stay 'no signal observed'; that run's exploratory z_mageq outcome is unchanged.
```

## Generator

Run from the repository root: `uv run python <this script>`. It prints the report to stdout.

```python
"""Render the confirmatory summary manifest.json as a text report. Reads the manifest only; writes stdout."""
import hashlib
import json
import sys

SUMMARY = "runs/loopback/20261203_195129_320835_confirmatory_summary/manifest.json"
raw = open(SUMMARY, "rb").read()
m = json.loads(raw)
s = m["summary"]
r = m["report"]
out = []
w = out.append
w("# Confirmatory session report, 2026-12-03 (generated)")
w("")
w(f"Generated read-only from `{SUMMARY}` (sha256 `{hashlib.sha256(raw).hexdigest()}`).")
w("Nothing in the run directory was modified. The generator script is reproduced at the end.")
w("")
w("## Result")
w("")
w(f"- Label: **{s['data_label']}**")
w(f"- Session type: `{s['session_type']}`; primary axis: `{s['primary_axis']}`")
w(f"- Pre-registered result (Signal_Rules (a)(b)(c) on VAD-on {s['primary_axis']}): **{s['result']}**")
w(f"- Rules: {s['rules']}; not met: {s['not_met']}")
w(f"- Strong-signal tier (own normalized WER <= 0.5 on at least 2 of C1, C2, D): **{s['strong_signal']}**")
w(f"- C1/C2 repeat agreement (normalized WER, no threshold): {s['c1_c2_repeat_agreement_norm_wer']:.3f}")
w(f"- Manifest status: `{m['status']}`, created `{m['created']}`")
w("")
w(f"## Primary candidate per capture ({s['primary_axis']})")
w("")
w("| Capture | VAD segments | Own WER raw / norm | Other WER raw / norm | Silent words | Transcript |")
w("|---|---|---|---|---|---|")
for row in r["z_mageq_rows"]:
    if "words" in row:
        w(f"| {row['capture']} | {row['vad_segments']} | - | - | {row['words']} | {('`' + row['transcript'] + '`') if row['transcript'] else '(empty)'} |")
    else:
        w(f"| {row['capture']} | {row['vad_segments']} | {row['own_raw']:.3f} / {row['own_norm']:.3f} | "
          f"{row['other_raw']:.3f} / {row['other_norm']:.3f} | - | `{row['transcript']}` |")
w("")
w(f"Mean own normalized WER: {s['per_candidate'][s['primary_axis']]['mean_own_norm']:.3f}")
w("")
w("## Exploratory candidates (never change the verdict)")
w("")
w("| Candidate | Label | Meets rules | Lower mean own WER than primary |")
w("|---|---|---|---|")
for e in s["exploratory"]:
    w(f"| {e['candidate']} | {e['label']} | {e['meets_rules']} | {e['lower_mean_own_wer']} |")
w("")
w("Candidates not listed here (Wiener z, z_prev, z_fixedlag, x, y, pc1) met neither condition.")
w("")
w("## Diagnostics")
w("")
g, g0 = s["z_mageq_gain"], s["z_mageq_original_gain"]
w(f"- z_mageq_sc gain (H_sc): min {g['min_db']:+.1f} dB, max {g['max_db']:+.1f} dB, "
  f"{g['n_at_cap']} of {g['n_bins']} bins at the +{g['cap_db']:g} dB cap")
w(f"- z_mageq gain (original Frozen_H): {g0['n_at_cap']} of {g0['n_bins']} bins at the cap")
f = s["freshness"]
w(f"- Calibration created `{f['calibration_created']}`, {f['calibration_after_precheck_s']:.0f} s after the C/D "
  f"precheck pass `{f['cd_precheck_created']}`")
w(f"- Held-out content-word overlaps (all must be empty): {s['overlap']['pairs']}")
w("")
w("## Capture directories")
w("")
for label, d in s["run_dirs"].items():
    w(f"- {label}: `{d}`")
w("")
w("## Disclosures (as recorded)")
w("")
for d in m["disclosures"]:
    w(f"- {d}")
w("")
w("## Report text (as recorded)")
w("")
w("```")
w(s["report_text"])
w("```")
w("")
w("## Generator")
w("")
w("Run from the repository root: `uv run python <this script>`. It prints the report to stdout.")
w("")
w("```python")
w(open(sys.argv[0]).read().rstrip())
w("```")
print("\n".join(out))
```
