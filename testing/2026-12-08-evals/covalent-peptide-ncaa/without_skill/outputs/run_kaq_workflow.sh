#!/usr/bin/env bash
# KAQ (acrylamide-Lys) / Cys145 covalent complex: ff19SB parametrization + OPC system build
#   ./run_kaq_workflow.sh prep    complex.pdb -> complex_amber.pdb, disulfides.leap (checks names, SG-C3, residue numbers)
#   ./run_kaq_workflow.sh qm      (re)write kaq_alpha/beta.gjf and *_psi4.py; then run them (Gaussian 16 or Psi4)
#   ./run_kaq_workflow.sh resp    ESP -> two-stage, two-conformation RESP -> resp2.chg
#   ./run_kaq_workflow.sh lib     CMAP + KAQ.mol2 + frcmod.KAQ -> KAQ.lib, parameter/CMAP test
#   ./run_kaq_workflow.sh build   solvate (OPC), neutralize, add SALT_M NaCl -> complex_opc.parm7/.rst7, checks
#   ./run_kaq_workflow.sh hmr     optional: hydrogen mass repartitioning -> complex_opc_hmr.parm7 (4 fs)
# Environment: AMBERHOME (AmberTools 26) must be set; SALT_M (default 0.15 M, 0 = neutralize only).
set -euo pipefail
cd "$(dirname "$0")"
: "${AMBERHOME:?source \$AMBERHOME/amber.sh (AmberTools 26) first}"
PY=${PY:-python3}
SALT_M=${SALT_M:-0.15}

leap_ok() {   # tleap can exit 0 even when it fails, so check the log and the output file
  local log=$1 out=$2
  if [ ! -s "$out" ] || grep -Eq "FATAL|Could not find|does not have a type|Parameter file was not saved" "$log"; then
    echo "tleap failed - see $log:"
    grep -E "FATAL|Could not find|does not have a type|not saved|Error" "$log" | head -20 || true
    exit 1
  fi
}

case "${1:-}" in
prep)
  $PY kaq_param.py prep-pdb complex.pdb -o complex_amber.pdb ;;
qm)
  $PY kaq_param.py build-model
  echo "Gaussian 16:  g16 < kaq_alpha.gjf > kaq_alpha.log ; g16 < kaq_beta.gjf > kaq_beta.log"
  echo "or Psi4:      python3 kaq_alpha_psi4.py ; python3 kaq_beta_psi4.py   (write kaq_*.esp directly)" ;;
resp)
  for c in alpha beta; do
    if [ -f kaq_$c.log ]; then
      [ "$(grep -c 'Normal termination' kaq_$c.log)" -ge 2 ] || { echo "kaq_$c.log: both Gaussian jobs must end normally"; exit 1; }
      espgen -i kaq_$c.log -o kaq_$c.esp
    fi
    [ -s kaq_$c.esp ] || { echo "missing kaq_$c.esp"; exit 1; }
  done
  cat kaq_alpha.esp kaq_beta.esp > kaq_2conf.esp      # same order as the molecules in resp*.in
  $PY kaq_param.py resp-inputs
  resp -O -i resp1.in -o resp1.out -p resp1.pch -t resp1.chg -e kaq_2conf.esp
  resp -O -i resp2.in -o resp2.out -p resp2.pch -q resp1.chg -t resp2.chg -e kaq_2conf.esp
  grep -i -A4 "statistics of the fitting" resp2.out || true ;;
lib)
  $PY kaq_param.py cmap -o frcmod.KAQ_cmap
  geom=kaq_alpha.log; [ -f "$geom" ] || geom=kaq_alpha_opt.xyz
  $PY kaq_param.py assemble --charges resp2.chg --geom "$geom"
  rm -f KAQ.lib KAQ_test.parm7 KAQ_test.rst7
  tleap -f make_KAQ_lib.leap > make_KAQ_lib.log 2>&1 || true
  leap_ok make_KAQ_lib.log KAQ_test.parm7
  $PY kaq_param.py check-prmtop KAQ_test.parm7 ;;
build)
  rm -f complex_opc.parm7 complex_opc.rst7
  tleap -f build_system.leap > build_system.log 2>&1 || true
  leap_ok build_system.log complex_opc.parm7
  nwat=$(grep -Eo "Added [0-9]+ residues" build_system.log | head -1 | grep -Eo "[0-9]+" || true)
  nion=$(awk -v w="${nwat:-0}" -v c="$SALT_M" 'BEGIN{printf "%d", c*w/55.5 + 0.5}')
  if [ "$nion" -gt 0 ]; then
    echo "$nwat waters -> adding $nion Na+/Cl- pairs (${SALT_M} M)"
    sed "s/^# @SALT@.*/addIonsRand mol Na+ $nion Cl- $nion/" build_system.leap > build_system_salt.leap
    rm -f complex_opc.parm7 complex_opc.rst7
    tleap -f build_system_salt.leap > build_system_salt.log 2>&1 || true
    leap_ok build_system_salt.log complex_opc.parm7
  fi
  $PY kaq_param.py check-prmtop complex_opc.parm7 ;;
hmr)
  printf "HMassRepartition\noutparm complex_opc_hmr.parm7\n" > hmr.parmed
  parmed -O -p complex_opc.parm7 -i hmr.parmed ;;
*)
  sed -n '2,9p' "$0"; exit 1 ;;
esac
