# KAQ–Cys145 covalent complex: ff19SB parametrization and OPC system build

I've written a complete workflow, but I could not run any of it against real Amber or QM programs (AmberTools isn't installed in my sandbox). I tested the Python parts and the driver logic on made-up structures, stand-in programs and a mock copy of the ff19SB files. The real proof comes in your `lib` and `build` stages: tleap has to save the topologies without errors, and `check-prmtop` has to pass.

The order of operations is: clean the PDB → run QM on two model conformations → RESP charges → KAQ library plus missing parameters plus CMAP → solvated, neutralized system.

## Files

| File | What it is |
|---|---|
| `run_kaq_workflow.sh` | Driver script with stages `prep`, `qm`, `resp`, `lib`, `build` (and an optional `hmr`) |
| `kaq_param.py` | Helper script (Python 3, standard library only). Commands: `prep-pdb`, `build-model`, `resp-inputs`, `cmap`, `assemble`, `check-prmtop` |
| `kaq_alpha.gjf`, `kaq_beta.gjf` | Gaussian 16 inputs. Each one does an HF/6-31G* optimization with phi/psi frozen, then (after `--Link1--`) computes the HF/6-31G* Merz–Kollman ESP |
| `kaq_alpha_psi4.py`, `kaq_beta_psi4.py` | The same calculation with Psi4, if you don't have Gaussian; they write the `.esp` files directly |
| `kaq_alpha.pdb`, `kaq_beta.pdb` | The RESP model compound, for viewing |
| `resp1.in`, `resp2.in` | Two-stage RESP inputs fitting both conformations together |
| `make_KAQ_lib.leap` | tleap input that builds `KAQ.lib` and saves a small test topology to catch missing parameters or a missing CMAP |
| `build_system.leap` | tleap input for the full system: ff19SB + OPC, the Cys145–KAQ9 bond, truncated octahedron, neutralization |

## Running it

```bash
source $AMBERHOME/amber.sh            # AmberTools 26
cp /path/to/complex.pdb .             # in the folder with the files above
./run_kaq_workflow.sh prep            # writes complex_amber.pdb and disulfides.leap
g16 < kaq_alpha.gjf > kaq_alpha.log   # or: python3 kaq_alpha_psi4.py
g16 < kaq_beta.gjf  > kaq_beta.log    # or: python3 kaq_beta_psi4.py
./run_kaq_workflow.sh resp            # espgen, then RESP stage 1 and 2 -> resp2.chg
./run_kaq_workflow.sh lib             # frcmod.KAQ_cmap, KAQ.mol2, frcmod.KAQ, KAQ.lib, test + checks
./run_kaq_workflow.sh build           # complex_opc.parm7/.rst7/.pdb, neutralized + 0.15 M NaCl
./run_kaq_workflow.sh hmr             # optional: complex_opc_hmr.parm7 for a 4 fs time step
```

- **Salt:** set `SALT_M=0` to neutralize only, or another value for a different NaCl concentration. The ion count is 0.15 × N_water / 55.5, using the water count from the first tleap pass.
- **`prep` checks:**
  - it strips hydrogens and renames A:CYS145 to CYX;
  - it writes TER records only between the two chains;
  - it puts any out-of-order KAQ HETATM records back in sequence;
  - it reports the SG–C3 distance and checks the KAQ heavy-atom names;
  - it detects other disulfides and lists the histidines;
  - it confirms the tleap residue numbers used in `build_system.leap`.

## Charges (RESP, consistent with ff19SB)

ff19SB uses the ff94-style charges: RESP fitted to HF/6-31G* ESPs of capped dipeptides. KAQ is derived the same way.

- **Model compound:** ACE–KAQ–NME, 45 atoms. Cys145 is represented by an S–CH3 group on C3, so C2/C3 and their hydrogens see the sulfur they are bonded to in the complex.
- **Conformations:** alpha (phi, psi = −60°, −40°) and beta (−120°, 130°), with an extended side chain and trans amides.
- **Fit:** standard two stages (restraint weights 0.0005 then 0.001, hydrogens not restrained). Both conformations are fitted together, with each atom forced to the same charge in both.
- **Fixed charges:**
  - ACE and NME caps: the standard Amber values (each cap sums to 0).
  - KAQ N, H, C, O: the ff19SB values for neutral residues, −0.4157 / 0.2719 / 0.5973 / −0.5679.
  - Model S: the CYX SG charge, −0.1081.
  - The methyl stands in for the rest of the Cys residue and is constrained to sum to +0.1081.
- **Result:** KAQ comes out exactly neutral (CA + HA + side chain = +0.1144), and it was fitted against the SG charge it actually sees in the simulation. I checked this constraint set with a toy fit; the only redundancy is the usual repeated total-charge row of any multi-conformation fit.
- **Stage 2** refits only the six CH2 groups (CB, CG, CD, CE, C2, C3) with their hydrogens made equivalent. Everything else is frozen.
- **`assemble`** confirms the fixed values held, rounds to 4 decimals and puts the rounding residue on CA.
- **Cys145** is a standard CYX (no HG, standard ff19SB charges).

## Atom types and missing parameters

**Atom types.**
- Copied from ff19SB's LYS: N, H, CA, HA, CB…CE and their hydrogens, C and O. `assemble` reads these from the LYS entry of the library that `leaprc.protein.ff19SB` loads on your machine, rather than hard-coding them. So KAQ gets exactly Lys's backbone and chi1–chi3 torsion parameters and the same backbone atom types.
- Set explicitly:
  - HE2/HE3 = H1 (Lys uses HP, which is for a carbon next to NH3+);
  - NZ = N and HZ = H (secondary amide);
  - C1 = C and O1 = O;
  - C2 = CT with HC hydrogens;
  - C3 = CT with H1 hydrogens (as for Cys CB / Met CG).

**Missing parameters.**
- `assemble` parses the parameter files that `leaprc.protein.ff19SB` loads (`loadamberparams` lines). It lists every bond, angle and torsion of KAQ, including those across the C3–SG link into CYX, using tleap's matching rules (explicit match first, then X-B-C-X).
- For each term that is absent, it writes the value the term would have if ff19SB's special sp3-carbon types (C8, 2C, 3C, XC, CX) were plain CT.
- These are written to `frcmod.KAQ` as explicit (non-wildcard) entries. They are new type combinations, so no standard residue's parameters change.
- On my mock ff19SB files the script found 9 such terms, all at the CE–NZ junction: the C8–N bond, four angles, and the torsions about C8–N (the C–N–C8–C8 torsion as CT–CT–N–C, the others as X–CT–N–X). On your installation it prints its own list, and it stops if something has no analogue.
- Impropers for NZ and C1 are covered by the generic X-X-N-H and X-X-C-O terms.

**CMAP — the ff19SB-specific trap.**
- ff19SB's backbone correction is a residue-specific CMAP chosen by residue name, so a new residue name gets no CMAP at all.
- `kaq_param.py cmap` copies the LYS block of `frcmod.ff19SB` unchanged into `frcmod.KAQ_cmap`, with KAQ as its only residue.
- `check-prmtop` then fails if KAQ has no CMAP term in `KAQ_test.parm7` or in the final topology.
- Fallback if tleap ignores the separate file: `python3 kaq_param.py cmap --mode leaprc` writes a copy of `frcmod.ff19SB` with KAQ added to the LYS list, plus `leaprc.protein.ff19SB_KAQ`. Source that leaprc instead of the standard one and drop the `frcmod.KAQ_cmap` line.

## The system (`build_system.leap`)

- **Force fields:** `leaprc.protein.ff19SB` and `leaprc.water.opc` (OPC water, OPCBOX, and the matching ion parameters), then `frcmod.KAQ`, `frcmod.KAQ_cmap` and `KAQ.lib`, then `loadpdb complex_amber.pdb`.
- **Covalent bond:** `bond mol.124.SG mol.319.C3`. tleap numbers residues 1…N in file order, so chain A 22–331 becomes 1–310 (Cys145 → 124) and chain B 1–14 becomes 311–324 (KAQ9 → 319). `prep` stops if this doesn't match your PDB.
- **Disulfides:** `source disulfides.leap` adds any other disulfide bonds.
- **Solvent and ions:** `solvateOct mol OPCBOX 12.0`, then neutralization with `addIonsRand`. The driver adds the NaCl in a second tleap pass.
- **Termini:** the peptide's free charged termini come from tleap's default terminal residues.
- **Final checks:** `check-prmtop` confirms total charge 0, KAQ charge 0, that C3 is bonded to the SG of a CYX without HG, and that KAQ has a CMAP term.

## Things to check yourself

1. **Atom names.** The KAQ heavy atoms in `complex.pdb` must be named N CA C O CB CG CD CE NZ C1 O1 C2 C3 (`prep` warns if not). Hydrogens are stripped and rebuilt by tleap.
2. **Protonation and termini.** Check histidine states (tleap's default is HIE; `prep` lists them), especially near Cys145. If residues 22 and 331 are truncation points rather than real termini, consider ACE/NME caps instead of charged termini.
3. **Approximations.**
   - CYX charges on a thioether-linked Cys; the KAQ fit compensates through the fixed SG charge.
   - The LYS CMAP is borrowed for KAQ.
   - The CE–NZ terms are CT analogues.
4. **Before MD.**
   - tleap places the C3/HZ hydrogens from the template geometry, so minimize with heavy-atom restraints first.
   - For pmemd.cuda nothing special is needed: CMAP is supported, and OPC's extra point is handled from the prmtop.
   - Use `ntc=2, ntf=2` with 2 fs, or the HMR topology with 4 fs.
