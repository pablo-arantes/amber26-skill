#!/bin/bash
# KAQ = N6-acryloyl-L-lysine after thia-Michael addition to Cys145:  CA-CB-CG-CD-CE-NZ(HZ)-C1(=O1)-C2H2-C3H2-SG(Cys145)
# Charges, library and missing parameters for ff19SB (the manual's Scenario 2, §3.1.1 p.35-36), and the PDB that
# build_complex.leap loads. AmberTools 26; Gaussian (HF/6-31G* ESP) runs outside Amber. Citations are §section p.page
# of the Amber 2026 Reference Manual (Amber26.pdf); steps it does not describe are marked "not in the manual".
# Run every stage in one folder holding this script, the other input files and complex.pdb:
#   bash parametrize_kaq.sh pdb     # complex.pdb -> complex_amber.pdb; prints and checks LEaP's residue numbers
#   bash parametrize_kaq.sh model   # complex.pdb -> KAQ_capped_heavy.pdb/.sdf (heavy atoms of the capped model)
#        add hydrogens without moving the heavy atoms, e.g.  obabel KAQ_capped_heavy.sdf -O KAQ_capped_H.sdf -h
#   bash parametrize_kaq.sh name    # names the hydrogens, fixes the atom order -> KAQ_capped.pdb
#   bash parametrize_kaq.sh qm      # Gaussian input KAQ_capped.com; run Gaussian -> KAQ_capped.log
#   bash parametrize_kaq.sh fit     # RESP charges, KAQ.prepin, KAQ.lib, KAQ.frcmod, KAQ_link.frcmod, frcmod.ff19SB_KAQ
# then: tleap -f build_complex.leap > build_complex.log ; parmed -p complex_solv.parm7 -i check_kaq.parmed
set -euo pipefail

RES=KAQ                  # residue name in complex.pdb, KAQ.lib and frcmod.ff19SB_KAQ: 1-3 characters (§16.1.1 p.328)
MODEL=${RES}_capped      # capped model ACE-KAQ-NME with S-CH3 on C3 in place of Cys145 (side-chain cap: not in the manual)
PDB_IN=complex.pdb       # [choice] your structure
CYS=A:145                # chain:number of the linked Cys in complex.pdb
KAQ_AT=B:9               # chain:number of KAQ in complex.pdb
LEAP_NUMBERS=124,319     # Cys145 and KAQ in LEaP's numbering, as in build_complex.leap: A22-A331 -> 1-310, B1-B14 -> 311-324
HMODEL=${MODEL}_H.sdf    # [choice] the model after adding hydrogens (.sdf, .mol, .mol2, .pdb or .xyz)
ROUTE=${ROUTE:-A}        # charges: A = residuegen; B = respgen, resp, antechamber, prepgen one by one (ROUTE=B bash ... fit)
ALL_NAMES="CAY HY1 HY2 HY3 CY OY N H CA HA CB HB2 HB3 CG HG2 HG3 CD HD2 HD3 CE HE2 HE3 NZ HZ C1 O1 C2 H21 H22
           C3 H31 H32 SQ CQ HQ1 HQ2 HQ3 C O NT HNT CAT HT1 HT2 HT3"     # the model's 45 atoms in KAQ_resp.dat order

names() { awk '/^(ATOM|HETATM)/ {a = substr($0, 13, 4); gsub(/ /, "", a); print a}' "$1"; }

check_model() {          # each of the 45 names exactly once: residuegen, -tor and KAQ_resp.dat use them
  local n bad=0
  [ -s $MODEL.pdb ] || { echo "ERROR: no $MODEL.pdb (stages model and name)"; exit 1; }
  [ "$(names $MODEL.pdb | wc -l)" -eq 45 ] || { echo "ERROR: $MODEL.pdb must have 45 atoms"; bad=1; }
  for n in $ALL_NAMES; do
    [ "$(names $MODEL.pdb | grep -cx "$n")" -eq 1 ] || { echo "ERROR: atom $n must appear once in $MODEL.pdb"; bad=1; }
  done
  [ $bad -eq 0 ] || exit 1
}

case "${1:-}" in
pdb)
  # PDB for LEaP. The linked Cys becomes CYX: bare S, no HG (§13.2 p.238). TER after each chain, else
  # loadPdb bonds the last protein residue to the first peptide residue (§14.6.29 p.271, §13.3 p.239). Hydrogens
  # removed: LEaP builds them from the residue templates (§13.1 p.237, §14.6.29 p.271). No CONECT/LINK records, so the
  # SG-C3 bond comes only from build_complex.leap (§13.1 p.237; tleap reads CONECT records, §13.4 p.241). HETATM
  # records are written as ATOM. Also lists S-S pairs (renamed CYX; add their bond lines), HIS residues and gaps.
  python3 kaq_prep.py complex "$PDB_IN" complex_amber.pdb --cys $CYS --kaq $KAQ_AT --expect $LEAP_NUMBERS
  ;;

model)
  # Step 1: ACE-KAQ-NME at the complex geometry: ACE = CA, C, O of peptide residue 8; NME = N, CA of residue 10;
  # S-CH3 = SG, CB of Cys145, so the fit sees a sulfur on C3. Caps: §16.4.3 p.338, §22.5.3 p.412.
  python3 kaq_prep.py model "$PDB_IN" ${MODEL}_heavy --cys $CYS --kaq $KAQ_AT
  echo "Add the 25 hydrogens without moving the heavy atoms, e.g.  obabel ${MODEL}_heavy.sdf -O $HMODEL -h"
  echo "(Open Babel is not part of Amber; any editor that keeps the coordinates works), then: bash $0 name"
  ;;

name)
  # Hydrogens named after the atom they are bonded to; atom order of KAQ_resp.dat; stops if any atom has the wrong
  # number of hydrogens (neutral amide NZ-H, CH2 at C2 and C3, CH3 caps).
  python3 kaq_prep.py name ${MODEL}_heavy.pdb $HMODEL $MODEL.pdb
  ;;

qm)
  check_model
  # Step 2. Gaussian input, antechamber's default keyword line; -gv 1 adds iop(6/50=1), -ge names the gesp file
  # (§16.1.1 p.326, p.328 example 12). -seq n keeps the atom order of the model (the default y may change it, p.327);
  # step 3 reads the atom names back by order. -nc 0: the capped model is neutral. [choice] -gm/-gn memory and cores.
  # Route line read from the AmberTools 26.0 program (not in the manual):
  #   #HF/6-31G* SCF=tight Test Pop=MK iop(6/33=2) iop(6/42=6) opt   (+ iop(6/50=1)). HF/6-31G(d) ESP: §22.5.3 p.411
  # The opt is a full optimization; -tor freezes torsions (":1" = frozen, §16.1.1 p.326) at the complex geometry.
  FREEZE=${FREEZE:-1}    # [choice] 1: freeze the torsions below; 0: full optimization, antechamber's default (FREEZE=0 bash ... qm)
  idx() { names $MODEL.pdb | awk -v n="$1" '$1 == n {print NR; exit}'; }
  tor() { echo "$(idx $1)-$(idx $2)-$(idx $3)-$(idx $4):1"; }
  TOR="$(tor CY N CA C),$(tor N CA C NT)"                                       # phi, psi
  # [choice] also freeze chi1-chi5, the linker and C3-S (my choice, not the manual): a free gas-phase optimization of this
  # long side chain can fold it onto the backbone (intramolecular H-bonds) and give charges for that conformation.
  # SC_TOR="" lets them relax.
  SC_TOR="$(tor N CA CB CG),$(tor CA CB CG CD),$(tor CB CG CD CE),$(tor CG CD CE NZ),$(tor CD CE NZ C1)"
  SC_TOR="$SC_TOR,$(tor NZ C1 C2 C3),$(tor C1 C2 C3 SQ),$(tor C2 C3 SQ CQ)"
  [ -n "$SC_TOR" ] && TOR="$TOR,$SC_TOR"
  if [ "$FREEZE" = 1 ]; then
    antechamber -i $MODEL.pdb -fi pdb -o $MODEL.com -fo gcrt -gv 1 -ge $MODEL.gesp -nc 0 -seq n \
                -gm "%mem=4GB" -gn "%nproc=8" -tor "$TOR"
  else
    antechamber -i $MODEL.pdb -fi pdb -o $MODEL.com -fo gcrt -gv 1 -ge $MODEL.gesp -nc 0 -seq n \
                -gm "%mem=4GB" -gn "%nproc=8"
  fi
  grep "^#" $MODEL.com || true
  # The manual does not say how -tor appears in a gcrt file. Gaussian freezes torsions with opt=ModRedundant plus one
  # "D i j k l F" line per torsion after the coordinates (Gaussian syntax, not Amber):
  if [ "$FREEZE" = 1 ] && ! grep -qi "modredundant" $MODEL.com; then
    echo "CHECK $MODEL.com: no opt=ModRedundant, so the torsions are probably not frozen. Edit it by hand: opt -> opt=ModRedundant"
    echo "and add these lines after the blank line that ends the coordinates (see Gaussian's manual for the input order):"
    echo "$TOR" | tr ',' '\n' | sed 's/:1$//' | awk -F- '{print "D " $1 " " $2 " " $3 " " $4 " F"}'
  fi
  echo "Run Gaussian on $MODEL.com (output $MODEL.log), then: bash $0 fit"
  ;;

fit)
  : "${AMBERHOME:?set AMBERHOME (source amber.sh)}"
  P=$AMBERHOME/dat/leap/parm
  check_model
  # Step 3. ac file with Amber atom types and the model's atom names, read from the model PDB atom by atom (§16.1.1
  # p.328 example 11 and -a/-fa/-ao; -at amber for a modified residue, p.329; -an, -seq p.327); ESP points (§16.3.5 p.336)
  antechamber -i $MODEL.log -fi gout -o $MODEL.ac -fo ac -at amber -an n -seq n -a $MODEL.pdb -fa pdb -ao name
  espgen -i $MODEL.log -o $MODEL.esp
  if ! cmp -s <(names $MODEL.pdb) <(awk '$1 == "ATOM" {print $3}' $MODEL.ac); then
    echo "ERROR: atom names or order in $MODEL.ac differ from $MODEL.pdb"; exit 1
  fi
  # Amber types antechamber gave the residue's atoms (CA is CT here; make_lib.leap sets XC). Expect N/H, CT for CB-CE,
  # C2, C3, N/H for NZ/HZ, C/O for C1/O1.
  echo "types: $(awk '$1 == "ATOM" && $3 !~ /^(CAY|HY.|CY|OY|SQ|CQ|HQ.|NT|HNT|CAT|HT.)$/ {printf "%s:%s ", $3, $NF}' $MODEL.ac)"

  if [ "$ROUTE" = A ]; then
    # Step 4, route A: two-stage RESP, N/H/C/O fixed to ff19SB values, KAQ net charge 0, three caps removed, prepin
    # (§16.4.3 p.338-339; the third SEP_BOND line follows the AmberTools 26 sample file, not the manual)
    residuegen ${RES}_residuegen.in
  else
    # Step 4, route B: the manual's programs one by one; the atom numbers in KAQ_resp.dat must name the same atoms here
    awk 'NR == FNR {if ($1 == "ATOM") nm[$2] = $3; next}
         ($1 == "CHARGE" && nm[$3] != $4) || ($1 == "ATOM" && nm[$2] != $3) {print "ERROR: " FILENAME ": " $0; bad = 1}
         END {exit bad}' $MODEL.ac ${RES}_resp.dat
    rm -f QIN
    respgen -i $MODEL.ac -o $RES.respin1 -f resp1 -a ${RES}_resp.dat    # also writes QIN with the fixed charges (§16.3.6 p.336-337)
    respgen -i $MODEL.ac -o $RES.respin2 -f resp2 -a ${RES}_resp.dat
    resp -O -i $RES.respin1 -o $RES.respout1 -e $MODEL.esp -q QIN -t qout_stage1          # -q QIN: not in the manual
    resp -O -i $RES.respin2 -o $RES.respout2 -e $MODEL.esp -q qout_stage1 -t qout_stage2   # (§16.3.6 p.337)
    antechamber -i $MODEL.ac -fi ac -o ${RES}_resp.ac -fo ac -c rc -cf qout_stage2 -at amber -an n -seq n   # (§16.3.6 p.337)
    prepgen -i ${RES}_resp.ac -o $RES.prepin -f int -m $RES.mainchain -rn $RES -rf $RES.res               # (§16.3.4 p.336)
  fi
  [ -s $RES.prepin ] || { echo "ERROR: no $RES.prepin"; exit 1; }

  # Step 5. ff19SB library: C-alpha type XC, head N, tail C, C3 as connect2; writes KAQ.lib and KAQ_xc.mol2
  rm -f $RES.lib                                   # saveOff adds to an existing file (§14.6.37 p.273)
  tleap -f make_lib.leap > make_lib.log            # (§14.7 p.280)
  [ -s $RES.lib ] && [ -s ${RES}_xc.mol2 ] || { echo "ERROR: no $RES.lib or ${RES}_xc.mol2; see make_lib.log"; exit 1; }
  grep -E "Head atom|Tail atom|Connect atom" make_lib.log || true
  # CA must be XC and the residue's charges must add up to NET_CHARGE 0 (prepin -> lib -> mol2)
  awk '/^@<TRIPOS>ATOM/ {f = 1; next} /^@<TRIPOS>/ {f = 0}
       f && NF >= 9 {q += $9; if ($2 == "CA") ca = $6}
       END {printf "KAQ: CA type %s, charge sum %.4f\n", ca, q; exit (ca != "XC" || q > 0.001 || q < -0.001)}' \
      ${RES}_xc.mol2 || { echo "ERROR: CA must be XC and the charges must sum to 0"; exit 1; }

  # Step 6. Missing parameters against the files leaprc.protein.ff19SB loads, not the gaff.dat default (§16.1.2
  # p.329-330). No -a Y: it would print all parameters, including the zeroed phi/psi terms with XC (§3.1.1 p.36).
  # -atc XC.parmchk: parmchk2's type file has no XC (not in the manual; see XC.parmchk).
  parmchk2 -i ${RES}_xc.mol2 -f mol2 -o $RES.frcmod        -p $P/parm19.dat -afrc $P/frcmod.ff19SB -atc XC.parmchk  # KAQ, CA = XC
  parmchk2 -i $MODEL.ac      -f ac   -o ${RES}_link.frcmod -p $P/parm19.dat -afrc $P/frcmod.ff19SB  # capped model: terms at the S
  # The link carbon C3 is a CH2 next to CH2, so the link angle is CT-CT-S, which parm19.dat has (AmberTools 26.0 files,
  # not the manual). An "ATTN, need revision" line is a zero placeholder (§16.1.2 p.329) that LEaP takes silently.
  ATTN=0
  if grep -n "ATTN" $RES.frcmod ${RES}_link.frcmod; then
    ATTN=1
    echo "Give every ATTN term above a value in KAQ_attn.frcmod (analog terms of parm19.dat) and uncomment its line in build_complex.leap"
  fi
  # Torsions with XC, for review: no phi/psi (C-N-XC-C, N-XC-C-N) or phi'/psi' (C-N-XC-CT, CT-XC-C-N) term may appear (§3.1.1 p.36)
  sed -n '/^DIHE/,/^$/p' $RES.frcmod ${RES}_link.frcmod | grep "XC" || true

  # Step 7. LEU CMAP under the name KAQ: XXX appears only in CMAP_TITLE and CMAP_RESLIST (§3.1.1 p.36)
  sed "s/XXX/$RES/g" $P/frcmod.ff19SB_XXX > frcmod.ff19SB_$RES
  grep -n "$RES" frcmod.ff19SB_$RES
  if [ $ATTN -eq 1 ]; then echo "STOP: fix the ATTN terms before build_complex.leap"; exit 2; fi
  echo "Next: bash $0 pdb (if not done), then tleap -f build_complex.leap > build_complex.log"
  ;;

*)
  echo "usage: bash parametrize_kaq.sh pdb|model|name|qm|fit"; exit 1 ;;
esac
