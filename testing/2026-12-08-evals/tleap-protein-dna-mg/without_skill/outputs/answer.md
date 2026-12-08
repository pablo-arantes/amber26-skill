# tleap setup: protein + 20-bp DNA + 2 Mg²⁺ with ff19SB / OL21 / OPC

## Short answer

- **Force fields:** `leaprc.protein.ff19SB`, `leaprc.DNA.OL21` and `leaprc.water.opc`. OL21 is the DNA force field the Amber manual currently recommends; it replaces OL15. The Na⁺/Cl⁻ parameters for OPC come with `leaprc.water.opc`.
- **Mg²⁺ for OPC:** use the Li/Merz **12-6-4** set fitted for OPC (Li, Song, Li & Merz, *JCTC* 2020): `frcmod.ions234lm_1264_opc`, loaded *after* `leaprc.water.opc`.
  - Recent `leaprc.water.opc` files already give Mg²⁺ a plain 12-6 OPC set.
  - A 12-6 Mg²⁺ can match the hydration free energy or the Mg–O distance and coordination number, but not both.
  - 12-6-4 matches both. That matters for crystallographic ions held by carboxylates, phosphates and water.
- **Yes, there is an extra step.** tleap writes only the 12-6 part of the model. Before pmemd:
  1. Add the r⁻⁴ (C4) terms with ParmEd: `add12_6_4 :MG watermodel OPC`. This writes a `LENNARD_JONES_CCOEF` section into the prmtop. Always include `watermodel OPC`; otherwise ParmEd uses its default TIP3P C4 values.
  2. Run pmemd on the new prmtop with `lj1264 = 1` in `&cntrl`.

  Never simulate the prmtop that tleap writes. The σ/ε values in the 1264 file were fitted together with C4. Without C4, Mg²⁺ holds its ligands too weakly, and it isn't a valid 12-6 ion either.
- **Keep the crystallographic waters around the Mg²⁺ ions.** Step 0 explains why.

## 0. Prepare the PDB

```bash
pdb4amber -i complex.pdb -o complex_amber.pdb
```

Don't use `--dry`, because you want the crystal waters. In tleap both HOH and WAT map to OPC, and tleap builds the missing H atoms and the OPC extra point. Then check `complex_amber.pdb`:

- **Mg²⁺ first shells.** Each Mg²⁺ should have six oxygens at about 2.0–2.2 Å: waters, Asp/Glu carboxylates, phosphate OP1/OP2.
  - `solvateOct` deletes any box water that overlaps the ion, so a first-shell water missing from the PDB stays missing.
  - During minimization, Mg²⁺ then grabs the nearest phosphate or carboxylate oxygen instead.
  - Mg²⁺ ligand exchange takes microseconds or longer, so that wrong contact lasts the whole run.
  - If the structure lacks first-shell waters, model them in now.
- **TER records.** You need one after the protein chain and one after each DNA strand, and the two MG records must sit outside the polymer chains. pdb4amber normally handles this. Without them, tleap won't build the protein C-terminus or the DNA 3′ ends correctly.
- **5′ phosphates.** Amber's 5′-terminal DNA residues (DA5/DC5/DG5/DT5) end in a 5′-OH. If the first nucleotide of a strand has P/OP1/OP2 in the PDB, delete those atoms. Otherwise tleap creates atoms with no type and `saveAmberParm` fails.
- **Protein:**
  - Choose His tautomers deliberately; tleap treats plain HIS as HIE.
  - pdb4amber reports chain gaps. Model or cap missing loops, or tleap will bond across the gap.
  - For disulfides, pdb4amber renames the Cys to CYX. Check that the S–S bonds were made, or add `bond complex.<i>.SG complex.<j>.SG` after `loadPdb`.
- **Mg naming.** Residue `MG` with atom `MG` already matches tleap's MG ion unit (+2). Nothing to change.

## 1. tleap script: `tleap.in`

```
# tleap.in -- protein + 20-bp B-DNA duplex + 2 crystallographic Mg2+
#   ff19SB (protein) / OL21 (DNA) / OPC water
#   truncated octahedron, 12 A buffer; neutralize with Na+, then NaCl to 150 mM
#
# The NSALT placeholder on the second addIonsRand line is the number of NaCl
# pairs for 150 mM. build.sh fills it in. By hand:
#   NSALT = round(0.150 * Nwat / 55.5)
# where Nwat = every water in the box after solvateOct (crystal + added).

source leaprc.protein.ff19SB
source leaprc.DNA.OL21
source leaprc.water.opc        # OPC water plus its Na+/Cl- (and a 12-6 Mg2+) set

# Mg2+: Li/Merz 12-6-4 parameters fitted for OPC. Must come AFTER
# leaprc.water.opc so they replace its 12-6 Mg2+ entry. This file holds only
# the 12-6 half of the model; the r^-4 (C4) half is added afterwards with
# ParmEd (add1264.parmed). Never simulate the prmtop written below directly.
loadAmberParams frcmod.ions234lm_1264_opc

complex = loadPdb complex_amber.pdb     # pdb4amber output, crystal waters kept

check complex
charge complex

solvateOct complex OPCBOX 12.0

addIonsRand complex Na+ 0                        # neutralize
addIonsRand complex Na+ @NSALT@ Cl- @NSALT@      # NaCl to 150 mM

charge complex                                   # must be 0.000 now
saveAmberParm complex complex_solv_noC4.parm7 complex_solv.rst7
savePdb complex complex_solv.pdb
quit
```

## 2. 150 mM NaCl and the driver: `build.sh`

Number of NaCl pairs = round(0.150 × N_wat / 55.5). N_wat counts every water in the box after `solvateOct`, crystal waters included. 55.5 M is the molarity of pure water, so this is about 0.0027 × N_wat, or roughly 100 pairs for 37,000 waters.

`build.sh` runs the whole build:
1. Runs `tleap.in` up to `solvateOct` and counts the WAT residues.
2. Writes the pair count into a copy of the script (`tleap_final.in`) in place of `@NSALT@`.
3. Runs the real build, then the ParmEd step.

It stops if tleap couldn't open a leaprc, frcmod or PDB file, or wrote no prmtop.

To do it by hand: run up to `solvateOct`, add your crystal waters to the "Added N residues" number, compute the pairs, and put the result in place of both `@NSALT@`.

```bash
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
```

The script does what you asked: neutralize, then add 150 mM. With a strongly charged solute (the duplex alone is −38 e), that slightly overshoots the bulk salt concentration. If that matters, use SLTCAP or the "split the charge" rule: N₊ = N₀ + |Q|/2 and N₋ = N₀ − |Q|/2, with N₀ from the formula above and Q the net charge of the complex.

## 3. ParmEd step: `add1264.parmed`

```
parm complex_solv_noC4.parm7
add12_6_4 :MG watermodel OPC
outparm complex_solv.parm7
quit
```

Run it with `parmed -O -i add1264.parmed` (build.sh does this). Afterwards, `grep -c LENNARD_JONES_CCOEF complex_solv.parm7` should print 1.

- If ParmEd rejects `watermodel OPC`, your AmberTools is older than the OPC ion sets. Upgrade rather than borrowing TIP3P C4 values.
- If it stops on an atom type with no polarizability:
  1. Copy `$AMBERHOME/dat/leap/parm/lj_1264_pol.dat` and add that type.
  2. Run `add12_6_4 :MG watermodel OPC polfile mypol.dat`.

## 4. pmemd

Use `complex_solv.parm7` (not `complex_solv_noC4.parm7`) with `complex_solv.rst7`. Add these settings to every mdin (minimization, heating, equilibration, production):

```
 &cntrl
   ...                    ! your usual settings
   lj1264 = 1,            ! use the C4 terms written by add12_6_4
   ntc = 2, ntf = 2,      ! MD steps: OPC is rigid (SETTLE); its extra point is handled automatically
 /
```

pmemd, pmemd.cuda and sander all support 12-6-4. During heating and early equilibration, include `:MG` in the positional-restraint mask along with the solute heavy atoms, then release it.

## If you'd rather not use 12-6-4

- **12-6 for OPC:** load `frcmod.ions234lm_iod_opc` or `frcmod.ions234lm_hfe_opc` the same way, after `leaprc.water.opc`. No ParmEd step and no `lj1264` are needed.
  - IOD gets the Mg–O distance and coordination right, so it is the better 12-6 choice for a structural site.
  - HFE gets the hydration free energy right.
- **Don't** use Mg²⁺ parameters fitted for TIP3P or TIP4P-Ew, or the old Åqvist set, with OPC. Ion parameters only work with the water model they were fitted for.
- **If Mg²⁺–phosphate binding or water-exchange kinetics are the focus:** the Schwierz group's microMg/nanoMg parameters refit for OPC (Grotz & Schwierz, *J. Chem. Phys.* 2022) are a well-validated alternative. They don't ship with AmberTools, so you would add them by hand following the paper.

**Check file names on the first run.** The ion frcmod names have changed slightly between AmberTools releases. `ls $AMBERHOME/dat/leap/parm/frcmod.ions*opc*` shows what your install has. The "Loading parameters" lines in `tleap_final.log` show what tleap actually read. I tested build.sh's logic with stand-in tleap/parmed programs, not a real AmberTools install, so read those log lines once.

## Run order

```bash
pdb4amber -i complex.pdb -o complex_amber.pdb    # then inspect it (step 0)
bash build.sh                                    # -> complex_solv.parm7 (with C4) + complex_solv.rst7
```
