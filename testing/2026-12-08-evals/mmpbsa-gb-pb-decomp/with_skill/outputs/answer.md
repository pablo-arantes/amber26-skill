# MMPBSA.py: GB (OBC2) and PB at 150 mM, last 100 ns, per-residue decomposition (idecomp=2)

I saved the input as `mmpbsa.in`. It passes the skill's input checker (`check_input.py`: 0 errors, 0 warnings). Citations give the section and PDF page of the Amber26 Reference Manual. Anything that is my own choice or not from the manual is labelled.

## 1. MMPBSA.py input: `mmpbsa.in`

```
MM-GBSA (OBC2, igb=5) and MM-PBSA at 150 mM, last 100 ns of prod.nc every 100 ps, per-residue decomposition (idecomp=2)
# Citations: section and PDF page of the Amber26 Reference Manual (chapter 40 = MMPBSA.py).
# Input rules (40.3.1 p.953, p.960): comments only on lines that start with #, never after a value;
# commas between variables; strings in quotes; lines between namelists are ignored.
#
# Frames (40.3.1 p.953-954): 200 ns at 10 ps per frame = 20000 frames (check: cpptraj -tl, 38.2.1 p.727).
#   startframe=10001 to endframe=20000 is the last 100 ns; interval=10 takes every 10th frame (100 ps):
#   frames 10001, 10011, ... 19991 = 1000 snapshots.
# strip_mask (40.3.1 p.954): OPC water is residue WAT in the prmtop (3.7 p.56); the ions are Na+ and Cl-.
#   The printed default lists NA and CL, not Na+ and Cl-, so it is set here. Same colon-separated form as that default.
# verbose=2 also prints the bonded terms, which must cancel in a one-trajectory run (40.3.1 p.954, 40.3.5 p.963).
# keep_files=1 (the default) keeps the snapshot trajectories and sander outputs, so -rewrite-output can
#   reprint results without recomputing (40.3.1 p.953).
&general
  startframe=10001, endframe=20000, interval=10,
  strip_mask=":WAT:Na+:Cl-",
  verbose=2, keep_files=1,
/
# igb=5 is the OBC model II (4.1 p.72). It goes with mbondi2 radii, written into the dry topologies by
#   ante-MMPBSA.py --radii=mbondi2 (40.2.2 p.952, 14.6.40 p.274).
# saltcon: salt concentration in M (40.3.1 p.955).
&gb
  igb=5, saltcon=0.150,
/
# istrng: ionic strength in M; MMPBSA.py converts it to mM for pbsa (40.3.1 p.955). For 1:1 NaCl it equals the concentration.
# inp=2 (the default, 40.3.1 p.955): nonpolar term as a cavity term plus a dispersion term (6.2.2 p.90).
# radiopt is left at its default 1: Tan-Luo radii for standard residues, prmtop radii (here mbondi2) for
#   antechamber-built residues with GAFF atom types such as LIG (40.3.1 p.955, 6.2.3 p.91).
# The other PB options (indi, exdi, scale, fillratio, prbrad) keep their defaults (40.3.1 p.955).
&pb
  istrng=0.150, inp=2,
/
# idecomp=2: per-residue, 1-4 EEL added to EEL and 1-4 VDW added to VDW (40.3.1 p.957).
#   idecomp has no default and needs sander, which MMPBSA.py runs for it. Both the GB and the PB
#   calculation are decomposed (decomposition inputs for both, 40.3.6 p.963).
#   The manual says PBSA surface-area terms cannot be decomposed (40.3.4 p.962).
# [choice] dec_verbose=1: DELTA energies, total plus sidechain and backbone; 0 = DELTA total only,
#   3 = complex, receptor, ligand and DELTA, all three splits (40.3.1 p.957). With 0 or 2 only totals
#   reach the sander outputs, so -rewrite-output cannot add sidechain or backbone later.
# print_res is not set: every residue is printed (40.3.1 p.957). csv_format default 1 gives a CSV file (40.3.1 p.956).
&decomp
  idecomp=2, dec_verbose=1,
/
```

| Setting | Value | Why |
|---|---|---|
| Frames | `startframe=10001, endframe=20000, interval=10` | 200 ns at 10 ps per frame is 20,000 frames. Frames 10001-20000 are the last 100 ns. Taking every 10th frame (100 ps) gives 1000 snapshots (§40.3.1 p.953-954). |
| GB | `igb=5, saltcon=0.150` | igb=5 is OBC model II (§4.1 p.72). saltcon is in M (§40.3.1 p.955). |
| PB | `istrng=0.150, inp=2` | istrng is in M; MMPBSA.py converts it to mM for pbsa (§40.3.1 p.955). inp=2, the default, models the nonpolar term as cavity plus dispersion (§6.2.2 p.90). |
| Decomposition | `idecomp=2` | Per-residue, with 1-4 EEL added to EEL and 1-4 VDW added to VDW. It has no default and needs sander (§40.3.1 p.957). |
| Stripping | `strip_mask=":WAT:Na+:Cl-"` | The printed default, `:WAT:CL:CIO:CS:IB:K:LI:MG:NA:RB`, names NA and CL, not Na+ and Cl- (§40.3.1 p.954). OPC water is residue WAT in the prmtop, whatever the water model (§3.7 p.56). |

These are my choices, and you can change them:
- `verbose=2` also prints the bonded terms, as a consistency check (§40.3.1 p.954).
- `keep_files=1` is the default. It keeps the snapshot trajectories and sander outputs, so `-rewrite-output` can reprint the results without recomputing them (§40.3.1 p.953, §40.3.2 p.961).
- `dec_verbose=1` gives the per-residue DELTA total, sidechain and backbone terms. 0 gives the total only; 3 gives complex, receptor, ligand and DELTA (§40.3.1 p.957). With 0 or 2 only the totals are written to the sander outputs, so `-rewrite-output` can't add sidechain and backbone terms later (§40.3.1 p.957).
- `print_res` is not set, so every residue is printed (§40.3.1 p.957).

## 2. Commands, in run order

**Dry complex, receptor and ligand topologies** (§40.2.2 p.951-952):

```bash
ante-MMPBSA.py -p complex_solv.parm7 \
               -c complex.parm7 -r receptor.parm7 -l ligand.parm7 \
               -s ':WAT,Na+,Cl-' -n ':LIG' --radii=mbondi2
```

- `-s` strips water and ions from `complex_solv.parm7` to make `complex.parm7`. `-n ':LIG'` is stripped from the complex to make `receptor.parm7`. The receptor mask is the negation of that, so `ligand.parm7` contains LIG alone (§40.2.2 p.952).
- `--radii=mbondi2` writes the same radius set into all three files. It is the same as `set PBRadii mbondi2` in LEaP (§40.2.2 p.952). mbondi2 is the set to use with igb=5 (§4.1 p.72, §14.6.40 p.274).
- Without `--radii`, the radii already in `complex_solv.parm7` are kept, and LEaP's default set is mbondi (§14.6.40 p.274).
- All three topologies must have the same charges, force field and radii (§40.2.1 p.951). Making all of them from the one solvated file does that.

**MMPBSA.py** (flags: §40.3.2 p.960-961):

```bash
MMPBSA.py -O -i mmpbsa.in \
          -sp complex_solv.parm7 -cp complex.parm7 -rp receptor.parm7 -lp ligand.parm7 \
          -y prod.nc \
          -o FINAL_RESULTS_MMPBSA.dat -do FINAL_DECOMP_MMPBSA.dat -eo mmpbsa_per_frame.csv
```

`strip_mask` is applied to the trajectory through `-sp`, the solvated topology. `-eo` writes every energy term for every frame to a CSV file, which is useful for checking convergence.

The MPI version takes the same arguments (§40.3.3.2 p.961-962):

```bash
mpirun -np 16 MMPBSA.py.MPI -O -i mmpbsa.in \
       -sp complex_solv.parm7 -cp complex.parm7 -rp receptor.parm7 -lp ligand.parm7 \
       -y prod.nc \
       -o FINAL_RESULTS_MMPBSA.dat -do FINAL_DECOMP_MMPBSA.dat -eo mmpbsa_per_frame.csv
```

`-np 16` is a placeholder. Parallel scaling only starts to drop as the number of processes nears the number of frames, which is 1000 here (§40.3.3.2 p.961).

## 3. Checks

- **Before the run:** `cpptraj -p complex_solv.parm7 -y prod.nc -tl` should print `Frames: 20000` (§38.2.1 p.727). If it prints a different N, use `startframe=N-9999, endframe=N`.
- **After the run, header:** the output header shows the receptor and ligand masks MMPBSA.py guessed and the ligand residue name (§40.3.5 p.962). It should say LIG.
- **After the run, bonded terms:** with verbose=2 the bonded terms are shown. In this one-trajectory run their DELTA must be zero. An inconsistency warning means the results are "generally useless" (§40.3.5 p.963).
- **Imaging:** MMPBSA.py centers and images the stripped complex itself (§40.3.7 p.966). If the receptor has more than one chain, look through `_MMPBSA_complex.mdcrd.0` (kept with keep_files=1, §40.3.6 p.964) or the per-frame CSV for frames where a chain or the ligand has been imaged away.

## 4. Points to know

- **The PB nonpolar term is not decomposed.** The manual says PBSA surface-area terms cannot be decomposed (§40.3.4 p.962). Take per-residue nonpolar contributions from the GB table; sander's gbsa=2 surface-area option is meant for MM-GBSA decomposition (§4.1 p.74). The PB decomposition still covers the other terms.
- **PB radii.** With radiopt=1, the MMPBSA.py default, pbsa uses the Tan-Luo radii for standard residues. For antechamber-built residues with GAFF atom types, such as LIG, it uses the prmtop radii, which are mbondi2 here (§6.2.3 p.91, §40.3.1 p.955). Set `radiopt=0` in `&pb` to use the topology radii for every atom.
- **Cost.** This run does GB and PB with decomposition in sander for the complex, receptor and ligand, on 1000 frames. From general experience, not the manual: PB is the slow part, so use the MPI version. `keep_files=1` also leaves the temporary trajectories and mdout files on disk.
