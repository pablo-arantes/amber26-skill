#!/usr/bin/env python3
"""Regression tests for scripts/check_input.py (build-only; not shipped in the .skill).

Each case runs the checker on a small input in tests/check_input/ and states the findings it must
report (severity + a piece of the message). With only=True no other ERROR or WARN may appear.
Usage: tools/tests/run_check_input_tests.py [SKILL_DIR]
"""
import json
import subprocess
import sys
from pathlib import Path

SKILL = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent / "check_input"
CHECK = SKILL / "scripts" / "check_input.py"

CASES = [
    # (file, extra args, expected [(severity, text)], only)
    ("good_npt_prod.in", ["--engine", "pmemd.cuda", "--box", "60,60,60"], [], True),
    ("good_npt_prod.in", ["--engine", "pmemd.cuda", "--box", "25,25,25"], [("ERROR", "less than 3 x")], True),
    ("good_npt_prod.in", ["--engine", "pmemd.cuda", "--box", "28,28,28"], [("WARN", "within 5%")], True),
    ("good_npt_prod.in", ["--engine", "pmemd.cuda", "--prmtop", "hmr.parm7"], [], True),  # truncated octahedron, a=50
    ("shake_mismatch.in", [], [("WARN", "ntc=2 with ntf=1")], True),
    ("dt4_no_prmtop.in", [], [("NOTE", "above the .002 SHAKE maximum")], True),
    ("dt4_no_prmtop.in", ["--prmtop", "std.parm7", "--engine", "pmemd.cuda"],
     [("WARN", "standard masses"), ("ERROR", "less than 3 x")], True),
    ("dt4_no_prmtop.in", ["--prmtop", "hmr.parm7", "--engine", "pmemd.cuda"], [], True),
    ("dt4_no_prmtop.in", ["--prmtop", "hmr_water.parm7", "--engine", "pmemd.cuda"], [], True),
    ("langevin_no_gamma.in", [], [("WARN", "same as setting ntt=0")], True),
    ("npt_ntb1.in", [], [("WARN", "constant pressure needs ntb=2")], True),
    ("restart_ntx1.in", [], [("ERROR", "ntx must be 5")], True),
    ("ntr_no_mask.in", [], [("WARN", "no restraintmask"), ("NOTE", "-ref")], True),  # imin=1: netfrc is 0 already
    ("ntr_md_no_netfrc.in", [], [("NOTE", "netfrc=0"), ("NOTE", "-ref")], True),
    ("ntr_mask.in", [], [("NOTE", "-ref")], True),
    ("nmropt_no_end.in", [], [("ERROR", "TYPE=END")], True),
    ("heat_ok.in", [], [], True),
    ("heat_ok.in", ["--engine", "pmemd.cuda"], [], True),  # a TEMP0 ramp is supported on GPUs: no note needed
    ("gamd_bad_multiple.in", [], [("ERROR", "ntcmd=1000001 is not a multiple of ntave=50000")], True),
    ("gamd_bad_multiple.in", ["--engine", "sander"], [("ERROR", "not available in sander")], False),
    ("ligamd.in", ["--engine", "pmemd.cuda.MPI"], [("ERROR", "serial GPU pmemd")], True),
    ("ligamd.in", ["--engine", "pmemd.cuda"], [], True),
    ("gpu_limits.in", ["--engine", "pmemd.cuda"],
     [("ERROR", "belly"), ("ERROR", "nrespa != 1"), ("ERROR", "vlimit is not supported")], True),
    ("pmemd_imin5.in", ["--engine", "pmemd"], [("ERROR", "imin=5")], True),
    ("typos.in", [], [("ERROR", "ntpp is not a documented &cntrl variable"), ("ERROR", "single quotes"),
                      ("ERROR", "uppercase"), ("WARN", "nmropt=0")], True),
    ("mmpbsa_bad.in", [], [("ERROR", "no comma after endframe"), ("ERROR", "in-line '#'"),
                           ("ERROR", "idecomp"), ("NOTE", "read as startframe")], True),
    ("mmpbsa_good.in", [], [], True),
    ("leap_typo.leap", [], [("ERROR", "'loadpbd'")], True),
    ("cpptraj_typo.cpptraj", [], [("ERROR", "'trajn'")], True),
    ("leap_undocumented.leap", [], [("WARN", "'charge' is not documented")], True),
    # mdin values come from the mdin definition (23.6.2: 1, 5), not from pbsa's ntx list (6.2.2: 1, 2)
    ("ntx7_restart.in", [], [("WARN", "ntx=7 is not among the values listed in §23.6.2 p.434: 1, 5")], True),
    # an NFE CV file (&colvar only, read through cv_file) is not an mdin: no title line, no &cntrl
    ("nfe_colvar.cv", [], [], True),
    # netfrc (&ewald) is a PME setting: no note for a non-periodic run (ntb=0, igb=0)
    ("ntr_vacuum_md.in", [], [("NOTE", "-ref")], True),
    # "&end" instead of "/": accepted, but the manual calls it non-standard-conforming (23.4)
    ("amp_end.in", [], [("NOTE", "non-standard-conforming")], True),
    # a GROUP restraint block with ntr=0 is never read: say plainly that nothing is restrained
    ("group_ntr0.in", [], [("WARN", "none of these restraints")], True),
    # '!@H' excludes only atoms named H; '!@H=' is the manual's heavy-atom mask (25.1.1 p.514)
    ("mask_at_h.in", [], [("NOTE", "selects only atoms named H"), ("NOTE", "-ref")], True),
]


def main():
    fails = 0
    for fname, args, expect, only in CASES:
        cmd = [sys.executable, "-I", str(CHECK), fname, "--json"] + args
        out = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
        try:
            found = json.loads(out.stdout)[0]["findings"]
        except (json.JSONDecodeError, IndexError, KeyError):
            print(f"FAIL {fname} {' '.join(args)}: no JSON output\n{out.stderr[-800:]}")
            fails += 1
            continue
        problems = []
        for sev, text in expect:
            if not any(f["severity"] == sev and text in f["message"] for f in found):
                problems.append(f"missing {sev} '{text}'")
        if only:
            for f in found:
                if f["severity"] in ("ERROR", "WARN") and not any(
                        f["severity"] == sev and text in f["message"] for sev, text in expect):
                    problems.append(f"unexpected {f['severity']}: {f['message'][:100]}")
        label = f"{fname} {' '.join(args)}".strip()
        if problems:
            fails += 1
            print(f"FAIL {label}")
            for p in problems:
                print("     " + p)
        else:
            print(f"ok   {label}")
    print(f"\n{len(CASES) - fails}/{len(CASES)} cases passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
