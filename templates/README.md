# templates/

Starting inputs for common Amber26 workflows. Every setting carries a citation to the Amber 2026
Reference Manual (`§section p.page`, PDF page of Amber26.pdf), so each value can be checked in
`references/`.

## How to use a template

1. Copy it and replace every value marked `[choice]` with the value for your system. The comment
   says what the value controls. A `[choice]` value is a typical setting or the value from one of the
   manual's examples. It is not a manual default unless the comment says "default".
2. Check the edited file before running it:
   ```
   python3 scripts/check_input.py --engine pmemd.cuda --prmtop sys.parm7 --inpcrd sys.rst7 prod.in
   python3 scripts/check_input.py mmpbsa.in
   python3 scripts/check_input.py --kind tleap build.leap
   python3 scripts/check_input.py --kind cpptraj analysis.cpptraj
   ```

## Files

| File | What it is | Engine |
|---|---|---|
| `tleap/protein_ligand.leap` | ff19SB + OPC + GAFF2 complex; the dry MMPBSA.py topologies then come from ante-MMPBSA.py (command at the end of the file) | tleap |
| `tleap/nucleic_acid.leap` | DNA (OL24) or RNA (OL3), optionally with protein, in the load order the AmberTools 26 files need; Li/Merz Mg2+ options (12-6; 12-6-4 only without ff19SB, §22.8.1 p.422) | tleap |
| `tleap/check_topology.parmed` | ParmEd checks of a nucleic_acid.leap build: ff19SB alpha-carbon type, OL24 DG chi, ff19SB sulfur LJ, Mg2+ parameters (prints only) | parmed |
| `tleap/membrane.leap` | packmol-memgen command lines plus the by-hand LIPID21 LEaP step | packmol-memgen, tleap |
| `covalent_ncaa/` | peptide with a non-canonical residue whose side chain is bonded to a protein Cys, all ff19SB: capped-model RESP (residuegen, or respgen/resp/prepgen), C-alpha type XC, parmchk2 against the ff19SB files with an XC type file (`XC.parmchk`) and a value for the C-CT-S link angle it cannot estimate, CMAP copy, LEaP build with `bond`, ParmEd checks; `covalent_ncaa/README.md` gives the steps and what is not in the manual | antechamber, residuegen, parmchk2, tleap, parmed |
| `hmr/hmr.parmed` | hydrogen mass repartitioning for a 4 fs time step | parmed |
| `md/01_min.in` | minimization with solute restraints | pmemd(.cuda), sander |
| `md/02_heat.in` | NVT heating 0 to 300 K with a TEMP0 ramp | pmemd(.cuda), sander |
| `md/03_equil_npt.in` | NPT equilibration (Monte Carlo barostat), weak restraints | pmemd(.cuda), sander |
| `md/04_prod_npt.in` | NPT production, 2 fs | pmemd(.cuda), sander |
| `md/04_prod_npt_hmr.in` | NPT production, 4 fs; needs the HMR topology | pmemd(.cuda), sander |
| `md/04_prod_npt_membrane.in` | bilayer production, anisotropic scaling; MC barostat and surface tension options | pmemd(.cuda), sander |
| `gamd/gamd_dual.in` | GaMD dual boost (igamd=3): cMD, equilibration and production in one run | pmemd, pmemd.cuda (not sander) |
| `gamd/ligamd_dual.in` | LiGaMD_Dual (igamd=11), from the manual's sample | serial pmemd.cuda only |
| `ti/ti_relative_softcore.in` | one lambda window of a relative softcore TI, with MBAR energies | pmemd.cuda |
| `mmpbsa/mmpbsa_gb_pb.in` | MM/GBSA and MM/PBSA binding free energy | MMPBSA.py |
| `mmpbsa/mmpbsa_decomp.in` | per-residue decomposition (needs sander) | MMPBSA.py |
| `cpptraj/strip_autoimage.cpptraj` | image, strip water and ions, write a dry trajectory and topology | cpptraj |
| `cpptraj/analysis.cpptraj` | RMSD, ligand RMSD, RMSF, hydrogen bonds, Rg, ligand-pocket distance | cpptraj |

## A protein-ligand run, in order

```
tleap -f protein_ligand.leap                                                    # §14.7 p.280
parmed -p complex_solv.parm7 -i hmr.parmed                                      # 4 fs only; §15.2.1 p.296
pmemd.cuda -O -i 01_min.in -o 01_min.out -p complex_solv.parm7 -c complex_solv.rst7 \
           -r 01_min.rst7 -ref complex_solv.rst7                                # §24.6.5 p.509, -ref: §23.2 p.429
pmemd.cuda -O -i 02_heat.in -o 02_heat.out -p complex_solv.parm7 -c 01_min.rst7 \
           -r 02_heat.rst7 -x 02_heat.nc -ref 01_min.rst7
pmemd.cuda -O -i 03_equil_npt.in -o 03_equil.out -p complex_solv.parm7 -c 02_heat.rst7 \
           -r 03_equil.rst7 -x 03_equil.nc -ref 02_heat.rst7
pmemd.cuda -O -i 04_prod_npt.in -o prod.out -p complex_solv.parm7 -c 03_equil.rst7 \
           -r prod.rst7 -x prod.nc                                              # or gamd_dual.in
cpptraj -i strip_autoimage.cpptraj                                              # §38.2.1 p.726
ante-MMPBSA.py -p complex_solv.parm7 -c complex.parm7 -r receptor.parm7 -l ligand.parm7 \
               -s ':WAT,Na+,Cl-' -n ':LIG' --radii=mbondi2                   # §40.2.2 p.951-952
MMPBSA.py -O -i mmpbsa_gb_pb.in -sp complex_solv.parm7 -cp complex.parm7 \
          -rp receptor.parm7 -lp ligand.parm7 -y prod.nc                        # §40.3.2 p.960
```

The dry topologies come from ante-MMPBSA.py, not from separate `saveAmberParm` calls in LEaP (the
manual's §40.2.1 route). In the AmberTools 26.0 test (T4 lysozyme + benzene), the LEaP-saved receptor
had 6 impropers with another atom order than the complex, and MMPBSA.py printed "INCONSISTENCIES EXIST
WITHIN INTERNAL POTENTIAL" (DIHED 0.0087 +- 0.0435 kcal/mol; the manual calls such results generally
useless, §40.3.5 p.963). ante-MMPBSA.py topologies, which are stripped from the solvated one, gave no
warning. This is not in the manual.

With HMR, use `system.hmr.parm7` (the ParmEd output) as `-p` of pmemd, of ante-MMPBSA.py and as `-sp`
of MMPBSA.py. The manual asks that the MMPBSA.py topologies have the same charges, force field and
PBRadii (§40.2.1 p.951); it says nothing about masses.

## Points the manual makes that the templates rely on

- `ntx=5` when `irest=1` (§23.6.2 p.434).
- `ntt=3` with the default `gamma_ln=0` is the same as `ntt=0`; the manual's GaMD samples omit
  `gamma_ln`, so the GaMD templates add it (§23.6.7 p.438).
- `ntr=1`: set `netfrc=0` in `&ewald` for MD (§23.6.4 p.436); minimization does this itself (§23.7.2 p.464).
- 4 fs needs SHAKE plus HMR (`HMassRepartition`, default 3.024 Da; §15.2.2.25 p.311).
- GaMD: `ntave` about 4 x the number of atoms, and `ntcmdprep`, `ntcmd`, `ntebprep`, `nteb` multiples
  of it; `irest_gamd=1` reads `gamd-restart.dat` (§26.3.6 p.529).
- GPU limits (§24.6.1 p.505-506) are checked by `check_input.py --engine pmemd.cuda`.
- Lipids: the barostat and cutoff matter; with the MC barostat use an LJ force switch (§3.6 p.54).
