#!/usr/bin/env bash
# build.sh -- protein + DNA + 2 Mg2+ in OPC:
#   1) solvate once to count waters, 2) work out the NaCl pairs for 150 mM,
#   3) run the real tleap build, 4) add the Mg2+ 12-6-4 C4 terms with ParmEd.
# Needs tleap.in, add1264.parmed and complex_amber.pdb in the current
# directory, and AmberTools on PATH (source amber.sh first).
set -euo pipefail

CONC=0.150   # target NaCl concentration, mol/L

for exe in tleap parmed; do
  command -v "$exe" >/dev/null || { echo "$exe not found - source amber.sh first" >&2; exit 1; }
done

check_log() {   # stop if tleap could not open a leaprc/frcmod/PDB or hit a fatal error
  if grep -qE "Could not open|FATAL" "$1"; then
    grep -E "Could not open|FATAL" "$1" >&2
    echo "tleap problem - see $1" >&2
    exit 1
  fi
}

rm -f count.parm7 count.rst7 complex_solv_noC4.parm7 complex_solv.parm7 complex_solv.rst7

# 1) Pass 1: everything in tleap.in up to solvateOct (same force fields, PDB, box), no ions
sed -n '1,/^solvateOct/p' tleap.in > count.in
printf 'saveAmberParm complex count.parm7 count.rst7\nquit\n' >> count.in
tleap -f count.in > count.log 2>&1 || true
check_log count.log
[[ -s count.parm7 ]] || { echo "pass 1 wrote no prmtop - see count.log" >&2; exit 1; }

# 2) NaCl pairs = round(c * Nwat / 55.5), Nwat = all WAT residues (crystal + added)
NWAT=$(awk '/^%FLAG RESIDUE_LABEL/{f=1; next} /^%FLAG/{f=0} f{n+=gsub(/WAT/,"")} END{print n+0}' count.parm7)
NSALT=$(awk -v n="$NWAT" -v c="$CONC" 'BEGIN{printf "%d", n*c/55.5 + 0.5}')
echo "waters in box: $NWAT  ->  NaCl pairs for $CONC M: $NSALT"

# 3) Pass 2: the real build
sed "s/@NSALT@/$NSALT/g" tleap.in > tleap_final.in
tleap -f tleap_final.in > tleap_final.log 2>&1 || true
check_log tleap_final.log
[[ -s complex_solv_noC4.parm7 ]] || { echo "tleap wrote no prmtop - see tleap_final.log" >&2; exit 1; }
echo "final $(grep 'Total unperturbed charge' tleap_final.log | tail -n 1)"

# 4) Mg2+ 12-6-4: add the C4 terms (OPC values) -> complex_solv.parm7
parmed -O -i add1264.parmed > parmed.log 2>&1 || { echo "ParmEd failed - see parmed.log" >&2; exit 1; }
grep -q '%FLAG LENNARD_JONES_CCOEF' complex_solv.parm7 \
  || { echo "no C4 section in complex_solv.parm7 - see parmed.log" >&2; exit 1; }

echo "done: complex_solv.parm7 + complex_solv.rst7 (run pmemd with lj1264 = 1)"
