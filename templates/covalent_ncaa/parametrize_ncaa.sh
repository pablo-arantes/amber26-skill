#!/bin/bash
# Parametrize a non-canonical residue whose side chain is covalently bonded to a protein Cys, for
# ff19SB (Scenario 2, §3.1.1 p.35-36). Steps 2-7 of README.md. AmberTools 26 programs; Gaussian runs
# outside Amber. Needs the capped model ${MODEL}.pdb (README step 1) and, for "fit", ${MODEL}.log.
#   bash parametrize_ncaa.sh qm     # writes the Gaussian input; run Gaussian yourself
#   bash parametrize_ncaa.sh fit    # after Gaussian: charges, prepin, XAA.lib, frcmod files, CMAP file
set -euo pipefail

RES=XAA                  # [choice] residue name: 1-3 characters (§16.1.1 p.328), not a name any loaded library uses (§3.1.1 p.35);
                         #          the same name goes in make_lib.leap, build_complex.leap, check_ncaa.parmed and the PDB
MODEL=${RES}_capped      # [choice] capped model ACE-XAA-NME with S-CH3 in place of the Cys, hydrogens added (README step 1)
P=$AMBERHOME/dat/leap/parm

case "${1:-}" in
qm)
  # Step 2. Gaussian input with antechamber's default keyword line; -gv 1 adds iop(6/50=1) and -ge names the gesp file
  # (§16.1.1 p.326 options, p.328 example 12). -seq n keeps the atom order of the model (the default y lets antechamber
  # change it, p.327); step 3 and the atom numbers in XAA_resp.dat rely on that order. [choice] -nc: net charge of the
  # capped model (caps are neutral); -gm/-gn: Gaussian memory and cores.
  antechamber -i $MODEL.pdb -fi pdb -o $MODEL.com -fo gcrt -gv 1 -ge $MODEL.gesp -nc 0 -seq n \
              -gm "%mem=4GB" -gn "%nproc=8"
  # [choice] keep phi/psi at the complex geometry during the optimization: add
  #   -tor "5-7-9-26:1,7-9-26-28:1"    (CY-N-CA-C and N-CA-C-NT in the example atom order; ":1" = frozen, §16.1.1 p.326)
  #   and check that $MODEL.com contains them: the manual does not say how -tor appears in a gcrt file (README)
  # Route line, read from the AmberTools 26.0 program (not in the manual):
  #   #HF/6-31G* SCF=tight Test Pop=MK iop(6/33=2) iop(6/42=6) opt, plus iop(6/50=1). HF/6-31G(d) ESP: §22.5.3 p.411
  grep "^#" $MODEL.com || true
  echo "Run Gaussian on $MODEL.com (output $MODEL.log), then: bash parametrize_ncaa.sh fit"
  ;;

fit)
  # Step 3. ac file with Amber atom types and the model's atom names, read from the model PDB atom by atom, so the order
  # must not change (-seq n) (§16.1.1 p.328 example 11 and -a/-fa/-ao; -at amber for modified residues p.329; -an, -seq
  # p.327), and the ESP points (§16.3.5 p.336). Compare the atom names and order in $MODEL.ac with the model before step 4.
  antechamber -i $MODEL.log -fi gout -o $MODEL.ac -fo ac -at amber -an n -seq n -a $MODEL.pdb -fa pdb -ao name
  espgen -i $MODEL.log -o $MODEL.esp

  # Step 4, route A: two-stage RESP with N/H/C/O fixed, residue net charge fixed, three caps removed, prepin written
  # (§16.4.3 p.338-339; three SEP_BOND lines: AmberTools 26 sample, not the manual, see README)
  residuegen ${RES}_residuegen.in

  # Step 4, route B: the manual's programs one by one (same result; use it instead of route A, not after it)
  # respgen -i $MODEL.ac -o $RES.respin1 -f resp1 -a ${RES}_resp.dat         # also writes QIN with the fixed charges (§16.3.6 p.336-337)
  # respgen -i $MODEL.ac -o $RES.respin2 -f resp2 -a ${RES}_resp.dat
  # resp -O -i $RES.respin1 -o $RES.respout1 -e $MODEL.esp -q QIN -t qout_stage1        # -q QIN: README, "Not in the manual"
  # resp -O -i $RES.respin2 -o $RES.respout2 -e $MODEL.esp -q qout_stage1 -t qout_stage2   # (§16.3.6 p.337)
  # antechamber -i $MODEL.ac -fi ac -o ${RES}_resp.ac -fo ac -c rc -cf qout_stage2 -at amber -an n -seq n   # (§16.3.6 p.337)
  # prepgen -i ${RES}_resp.ac -o $RES.prepin -f int -m $RES.mainchain -rn $RES -rf $RES.res         # (§16.3.4 p.336)

  # Step 5. ff19SB library: C-alpha type XC, head N, tail C, link atom; writes $RES.lib and ${RES}_xc.mol2
  rm -f $RES.lib                                   # saveOff adds to an existing file (§14.6.37 p.273)
  tleap -f make_lib.leap > make_lib.log            # (§14.7 p.280)

  # Step 6. Missing parameters against the files leaprc.protein.ff19SB loads, not the gaff.dat default (§16.1.2 p.329-330).
  # No -a Y: it would print all parameters, including phi/psi terms with XC from parm19.dat (§3.1.1 p.36).
  # -atc XC.parmchk: parmchk2's type file has no XC; without it parmchk2 stops ("Atom type of XC does not exist in
  # PARMCHK.DAT") and terms the new side chain needs, such as XC-CT-N here, stay missing (README, "Not in the manual").
  parmchk2 -i ${RES}_xc.mol2 -f mol2 -o $RES.frcmod        -p $P/parm19.dat -afrc $P/frcmod.ff19SB -atc XC.parmchk   # the residue, C-alpha XC
  parmchk2 -i $MODEL.ac      -f ac   -o ${RES}_link.frcmod -p $P/parm19.dat -afrc $P/frcmod.ff19SB   # capped model: terms across the link
  # Each "ATTN, need revision" line is a zero placeholder (§16.1.2 p.329) that LEaP accepts silently: give every one a
  # value in a frcmod loaded after it. The example's C-CT-S angle is in XAA_link_angle.frcmod (README).
  grep -n "ATTN" $RES.frcmod ${RES}_link.frcmod || true
  # Torsions with XC: none of phi/psi (C-N-XC-C, N-XC-C-N) or phi'/psi' (C-N-XC-CT, CT-XC-C-N) may appear (§3.1.1 p.36).
  sed -n '/^DIHE/,/^$/p' $RES.frcmod ${RES}_link.frcmod | grep "XC" || true

  # Step 7. LEU CMAP under the new residue name: XXX appears only in CMAP_TITLE and CMAP_RESLIST (§3.1.1 p.36)
  sed "s/XXX/$RES/g" $P/frcmod.ff19SB_XXX > frcmod.ff19SB_$RES
  grep -n "$RES" frcmod.ff19SB_$RES
  ;;

*)
  echo "usage: bash parametrize_ncaa.sh qm|fit"; exit 1 ;;
esac
