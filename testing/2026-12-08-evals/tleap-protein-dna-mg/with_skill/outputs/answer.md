# tleap setup: protein + 20-bp DNA + 2 Mg2+ with ff19SB, OL24 and OPC

**Mg2+ parameters for OPC: `frcmod.ionslm_126_opc`.** This is the Li/Merz 12-6 "normal usage" set for OPC water. It covers ions from -1 to +4: for Mg2+ it uses the compromise (CM) set, and for Na+ and Cl- the HFE set. The manual recommends this set for normal MD (§3.8 p.59-60). Load it after `leaprc.water.opc`. Ion parameters are fitted to one water model (§3.8 p.59), so don't use the TIP3P files such as `frcmod.ions234lm_126_tip3p` with OPC.

**Is anything extra needed before pmemd? Not for this set.** The prmtop from tleap is final: there is no ParmEd step and no mdin flag to set. `lj1264` stays off because the topology has no C4 coefficients (§23.7.1 p.460). Only the 12-6-4 set needs an extra ParmEd step, and the manual says not to use 12-6-4 with ff19SB (see "The Mg2+ options" below). Three quick checks are still worth doing before production; they're listed at the end.

**Files:**
- `build_complex.leap`: the tleap script.
- `check_topology.parmed`: ParmEd checks of the result: net charge and ion counts, ff19SB and OL24 parameters, and the Mg2+ parameters.

## build_complex.leap

```
# LEaP: protein + 20-bp B-DNA duplex + 2 crystallographic Mg2+ (residue MG) in OPC water,
# truncated octahedron with a 12 A buffer, Na+ to neutralize, then 150 mM NaCl.
# Run: tleap -f build_complex.leap      (§14.7 p.280; messages also go to leap.log, §14.5 p.260)
# '#' starts a comment; LEaP ignores comments after commands (§14.7 p.280).
#
# Force fields: a protein with a nucleic acid may only use ff19SB with DNA.OL24 (or OL21) (§3 p.33, note 1);
# ff19SB is strongly recommended with OPC (§3.1.1 p.34).
# Load order. The manual's sample preamble sources ff19SB first (§3 p.33). In the AmberTools 26.0 files (not
# in the manual) leaprc.DNA.OL24 starts with "source oldff/leaprc.ff14SB", which reloads the ff14SB amino-acid
# templates, and loadOff overwrites existing units (§14.6.27 p.270): so OL24 goes first and ff19SB second.
# parm19.dat (loaded by ff19SB) also redefines OL24 DNA chi torsions (OS-CT-N*-CK/CM) with older values, and the
# later-loaded file wins (the manual only says frcmod values overwrite .dat values, §15.1.3 p.289), so the
# OL24 frcmod is loaded again after ff19SB. Verify the result with check_topology.parmed.

source leaprc.DNA.OL24                  # DNA: OL24, the recommended DNA force field (§3 p.33, §3.2.2 p.41)
source leaprc.protein.ff19SB            # protein: ff19SB (§3.1.1 p.34-35)
loadAmberParams ff-nucleic-OL24.frcmod  # OL24 torsions again, after parm19.dat (AmberTools 26.0 file name)
source leaprc.water.opc                 # water after the solute force fields (§3 p.33)

# Ions: Li/Merz 12-6 normal usage set for OPC water, -1 to +4 (§3.8 p.59): HFE set for Na+ and Cl-,
# compromise (CM) set for Mg2+. The manual recommends this set for normal MD (§3.8 p.60).
# §3.7 p.56 says leaprc.water.opc loads only the Joung/Cheatham monovalent ions; the AmberTools 26.0
# leaprc.water.opc loads this same file. Loaded here, last, Mg2+, Na+ and Cl- get it either way.
# No ParmEd step is needed for this set. (12-6-4 instead: see the notes; not with ff19SB, §22.8.1 p.422.)
loadAmberParams frcmod.ionslm_126_opc

# [choice] complex.pdb: the protein chain, both DNA strands (DA DC DG DT; LEaP adds the 5'/3' variants,
#   §3.2.3 p.41, §14.4.3 p.260), the two Mg2+ as residue MG, atom MG (the names in atomic_ions.lib), and a
#   TER record after the protein, after each strand and after each ion (§13.1 p.238). Another Mg atom name:
#   addPdbAtomMap (§14.6.8 p.263). The DNA 5' templates have no phosphate (§14.4.3 p.260): delete 5'-terminal
#   P, OP1 and OP2 atoms, or load terminal_monophosphate.lib if you want them (§3.3.3 p.42).
sys = loadPdb complex.pdb
# [choice] disulfides, if any: one line per CYX pair, LEaP residue numbers 1..N in file order (§14.6.11 p.264)
# bond sys.25.SG sys.80.SG
check sys                               # (§14.6.13 p.265) a nonzero net charge is expected at this point

solvateOct sys OPCBOX 12.0              # truncated octahedron, >= 12 A from the solute to the box edge (§14.6.42 p.276)
                                        # AmberTools 2026 fixed the octahedron clearance: boxes are larger than before (p.277)

# Neutralize with Na+ at random water positions (§14.6.6 p.263). If check reported a positive net charge,
# use Cl- here instead. (addIons would put the first cations between the phosphates, §14.6.5 p.262.)
addIonsRand sys Na+ 0

# 150 mM NaCl on top of the neutralizing Na+.
# [set] NaCl pairs = round(0.150 * N_wat / 55.5), where N_wat is the number of water residues solvateOct
#   reported adding (e.g. 25000 waters -> 68 pairs). Replace both NACL_PAIRS with that number and run again:
#   the solvation is deterministic, so the second run has the same water count (only the addIonsRand
#   positions change between runs, §14.6.6 p.263).
#   Until then this line is an illegal argument: tleap -f stops here (§14.5 p.260) and saves nothing.
#   For counts that give 150 mM in the bulk around the charged DNA, the manual points to Refs. 449 (SLTCAP)
#   and 450 (SPLIT) (§14.6.6 p.263).
addIonsRand sys Na+ NACL_PAIRS Cl- NACL_PAIRS

saveAmberParm sys complex_solv.parm7 complex_solv.rst7   # (§14.6.35 p.272)
savePdb sys complex_solv.pdb                             # for viewing (§14.6.38 p.273)
quit
```

## How to run it

```
tleap -f build_complex.leap     # run 1: prints the water count from solvateOct, then stops at the NaCl line
# replace both NACL_PAIRS with round(0.150 * N_wat / 55.5), then:
tleap -f build_complex.leap     # run 2: writes complex_solv.parm7, complex_solv.rst7 and complex_solv.pdb
parmed -p complex_solv.parm7 -c complex_solv.rst7 -i check_topology.parmed
```

Before run 1, check complex.pdb against the comment above `loadPdb` in the script: TER records after the protein, each strand and each ion; Mg2+ named residue MG, atom MG; no 5'-terminal phosphates.

## Choices that depart from the manual or need your input

1. **Load order.** The manual's sample preamble sources ff19SB first and then DNA.OL24 (§3 p.33). The script loads OL24, then ff19SB, then the OL24 frcmod a second time, then OPC. The reason is in the AmberTools 26.0 data files, which the manual doesn't describe:
   - `leaprc.DNA.OL24` starts with `source oldff/leaprc.ff14SB`. If it were loaded second, it would replace the ff19SB amino-acid templates with the ff14SB ones, because loadOff overwrites existing units (§14.6.27 p.270).
   - `parm19.dat`, which ff19SB loads, has older values for the OL24 chi torsions. The OL24 frcmod is therefore reloaded after it, since the file loaded last wins. The manual says only that frcmod values override `.dat` values (§15.1.3 p.289).

   `check_topology.parmed` confirms the result: XC alpha carbons on internal residues, the four-term OL24 chi on DG, the ff19SB sulfur LJ values, and the Mg2+ values.

2. **Ion file loaded by name.** The manual says `leaprc.water.opc` loads only the Joung/Cheatham monovalent ions and that divalent ions need their own frcmod (§3.7 p.56). The AmberTools 26.0 `leaprc.water.opc` already loads `frcmod.ionslm_126_opc`. Loading it again as the last parameter file gives the same Mg2+, Na+ and Cl- parameters in both cases. It also overrides any ion parameters the earlier leaprc files loaded.

3. **NaCl count: the one value I can't set without your PDB.** It depends on the number of waters, so the script has a deliberate placeholder, `NACL_PAIRS`.
   - On run 1, tleap reaches that illegal argument and stops (tleap -f stops at illegal arguments, §14.5 p.260). By then it has printed the water count, and it has written no topology.
   - Set the count to `round(0.150 * N_wat / 55.5)`. For example, 25,000 waters gives 68 pairs.
   - Counting from waters rather than from box volume isn't affected by LEaP's low starting density. The manual notes that the box shrinks during NPT and raises the concentration (§22.8.1 p.421).
   - As you asked, the salt goes on top of the neutralizing Na+. The duplex has 38 phosphates (the 5' residues have none, §14.4.3 p.260), so the neutralizing Na+ number a few dozen, and the salt concentration in the bulk will end up above 150 mM. If you want 150 mM in the bulk, the manual points to SLTCAP and SPLIT (Refs. 449 and 450, §14.6.6 p.263). SPLIT, from general knowledge rather than the manual: N(Na+) = N0 - Q/2 and N(Cl-) = N0 + Q/2, where N0 is the pair count above and Q is the solute's net charge. With SPLIT, drop the separate neutralization step.

4. **Box size.** AmberTools 2026 fixed how solvateOct computes the clearance to the truncated faces. The same command now makes a larger box than in older versions (§14.6.42 p.277), so keep that in mind if you compare with an older build.

## The Mg2+ options for OPC (all Li/Merz, §3.8 p.59-60)

- **`frcmod.ionslm_126_opc`**: the 12-6 normal usage set, recommended for normal MD. This is the one in the script.
- **`frcmod.ionslm_hfe_opc` and `frcmod.ionslm_iod_opc`**: the 12-6 HFE and IOD sets. The manual recommends the IOD set for structural refinement or structure-focused work.
- **`frcmod.ionslm_1264_opc`**: the 12-6-4 set. It gives much better structural, thermodynamic, kinetic and transport properties for Mg2+ (Ref. 149, §3.8 p.60). It also has these requirements:
  - **A ParmEd step after tleap:** `add12_6_4 :MG,Na+,Cl- watermodel OPC`, then `outparm` to a new prmtop (§15.2.2.6 p.299, §15.2.2.38 p.315). This file also replaces the Na+ and Cl- parameters, so all ion residues go in one mask; ParmEd can't add a second ion type in a later add12_6_4 call.
  - **pmemd settings:** PME only. sander, pmemd and pmemd.cuda turn `lj1264` on automatically when the coefficients are present, and it can't be combined with `fswitch` (§23.7.1 p.459-460, GPU support §24.2 p.500).
  - **Nucleic-acid terms:** the manual recommends Panteva et al.'s Mg2+-nucleic acid C4 terms but names no file for them (§3.8 p.60).
  - **Not with ff19SB.** The manual says 12-6-4 parameters are incompatible with ff19SB, that they were developed and validated with ff14SB, and that ProPrep skips them for ff19SB (§22.8.1 p.422). §3.8 doesn't mention this. A protein with DNA must use ff19SB (§3 p.33, note 1), so the manual's own rules leave the 12-6 set for your system.
- **PDB names:** `atomic_ions.lib` defines Mg2+ as residue MG, atom MG, type Mg2+ (AmberTools 26.0 file). If your PDB uses another atom name, map it with `addPdbAtomMap` (§14.6.8 p.263).

## Before production (general practice, not from the manual)

1. **Check the parameters.** In the `check_topology.parmed` output, each Mg2+ should show type Mg2+, charge 2.0, LJ radius 1.3300 and depth 0.0072. These are the AmberTools 26.0 values for `frcmod.ionslm_126_opc`; other values mean another ion file won.
2. **Keep the Mg2+ restrained with the solute during minimization and heating.**
   - solvateOct removes any water closer to a solute atom than the sum of their vdW radii (§14.6.42 p.276). So every Mg2+ inner-shell site (about 2.1 Å) that a protein or DNA oxygen doesn't already fill starts out empty.
   - With the DNA, protein and Mg2+ restrained, water fills those sites, rather than a nearby phosphate or carboxylate oxygen moving in.
   - A heavy-atom solute mask such as `restraintmask='!:WAT,Na+,Cl- & !@H='` with `ntr=1` (§23.6.4 p.436) already includes :MG.
   - If the crystal structure resolved waters around the Mg2+, putting them back into complex.pdb avoids the empty shell.
3. **Check the first shell after equilibration.** Each Mg2+ should have six oxygens at about 2.1 Å. Check each ion separately, because two Mg2+ in one site can share a bridging oxygen. Take each MG residue number N from the `printDetails :MG` output. Then in cpptraj (`cpptraj -p complex_solv.parm7 -y <equilibrated .rst7>`), run `mask "(:N<@2.6)&@O=" out mgN.dat` for each ion, followed by `run`. Each should list 6 oxygens (§38.12.49 p.856, distance masks §25 p.514). Mg2+ swaps ligands slowly compared with MD timescales, so the first shell it has when production starts is essentially the one you will sample.

## What I checked

- The skill's input checker, `check_input.py --kind tleap build_complex.leap`, reported 0 errors, 0 warnings and 0 notes. It checks only command names and quote characters.
- Amber isn't installed here, so neither tleap nor ParmEd has been run on these files. Your first tleap run and `check_topology.parmed` are the real test.
