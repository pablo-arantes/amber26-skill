# KAQ (acryloyl-lysine) bonded to Cys145: ff19SB + OPC parametrization and LEaP build

The workflow and the LEaP input are below. KAQ uses the manual's ff19SB "Scenario 2": C-alpha type XC, zeroed
backbone dihedrals and the generic LEU CMAP under the name KAQ (§3.1.1 p.35-36). Charges are RESP on a capped model
with the backbone charges fixed. Missing terms come from parmchk2 run against the ff19SB parameter files. The link is
made with `bond complex.124.SG complex.319.C3`.

Amber and Gaussian are not installed here, so nothing was run with them. I tested `kaq_prep.py` and the script's
control flow and checks on a made-up structure, with stand-in programs in place of the Amber tools. Citations are
`§section p.page` of the Amber 2026 Reference Manual (PDF pages).

## Files

| File | What it does |
|---|---|
| `parametrize_kaq.sh` | the workflow, in stages: `pdb`, `model`, `name`, `qm`, `fit` |
| `kaq_prep.py` | PDB helper (Python 3, standard library only). It prepares the PDB for LEaP, prints LEaP's residue numbers, extracts the capped model and names its hydrogens |
| `KAQ_residuegen.in` | RESP fit (route A, the default) |
| `KAQ_resp.dat`, `KAQ.mainchain` | the same fit with respgen, resp and prepgen run one by one (route B: `ROUTE=B bash parametrize_kaq.sh fit`) |
| `make_lib.leap` | builds `KAQ.lib`: sets CA to XC, head N, tail C and connect2 C3 |
| `XC.parmchk` | parmchk2 `-atc` file that defines XC, which parmchk2 does not know otherwise |
| `build_complex.leap` | builds the solvated, neutralized system with the covalent bond |
| `check_kaq.parmed` | ParmEd checks of the finished topology |

## Run order

Run all of this in one folder that holds these files and `complex.pdb`, with `$AMBERHOME` set:

```
bash parametrize_kaq.sh pdb      # -> complex_amber.pdb; prints and checks LEaP numbers 124 and 319
bash parametrize_kaq.sh model    # -> KAQ_capped_heavy.pdb/.sdf: heavy atoms of the capped model from complex.pdb
obabel KAQ_capped_heavy.sdf -O KAQ_capped_H.sdf -h   # or any tool that adds H without moving heavy atoms
bash parametrize_kaq.sh name     # -> KAQ_capped.pdb (45 atoms, fixed names and order, H count checked)
bash parametrize_kaq.sh qm       # -> KAQ_capped.com; then run Gaussian -> KAQ_capped.log
bash parametrize_kaq.sh fit      # -> KAQ.prepin, KAQ.lib, KAQ.frcmod, KAQ_link.frcmod, frcmod.ff19SB_KAQ
tleap -f build_complex.leap > build_complex.log
parmed -p complex_solv.parm7 -i check_kaq.parmed
```

Values marked `[choice]` in the files are yours to change:
- in `parametrize_kaq.sh`: the input file name, the hydrogenated-model file name, Gaussian memory and cores, and the
  frozen torsions;
- in `build_complex.leap`: the box distance, salt, and disulfide `bond` lines.

The `fit` stage stops with an error if any of these is wrong: the atom order in the ac file, CA not typed XC, KAQ
charges not adding up to 0, or parmchk2 leaving "ATTN" lines (exit status 2).

## How each part is set up

**Capped model and charges**
- The model is ACE-KAQ-NME taken from the complex geometry. ACE is built from CA/C/O of peptide residue 8 and NME
  from N/CA of residue 10 (capped-model RESP: §16.4.3 p.338, §22.5.3 p.412). An S-CH3 group made from SG/CB of
  Cys145 sits on C3, so the fit sees the sulfur (this side-chain cap is not in the manual).
- The fit is two-stage RESP on the HF/6-31G* ESP. That is antechamber's default Gaussian route, and HF/6-31G(d) is
  the ESP level in §22.5.3 p.411.
- Backbone charges are fixed to the ff19SB (amino19.lib) values: N -0.4157, H 0.2719, C 0.5973, O -0.5679. The
  manual's residuegen example uses N -0.4175 (§16.4.3 p.339).
- KAQ's net charge is 0, because the adduct is a neutral amide. The three caps are removed after the fit (residuegen:
  §16.4.3 p.338-339; respgen/resp/prepgen: §16.3.4-16.3.6 p.335-337).
- Gaussian optimization: by default phi/psi and the side-chain and link torsions are frozen at the complex geometry.
  A free gas-phase optimization can fold this long side chain onto the backbone. This is my choice, not the manual's:
  `SC_TOR=""` frees the side chain and `FREEZE=0` gives antechamber's full optimization.
- The manual does not say how `-tor` is written into a Gaussian input (§16.1.1 p.326). If `KAQ_capped.com` has no
  `opt=ModRedundant`, the script prints the `D i j k l F` lines to add by hand.

**Missing parameters**
- parmchk2 runs against `parm19.dat` + `frcmod.ff19SB`, the files `leaprc.protein.ff19SB` loads, not its gaff.dat
  default (§16.1.2 p.329-330). It does not use `-a Y`.
- It runs twice: on the XC-typed residue (with `-atc XC.parmchk`) and on the capped model, which covers the terms
  next to the sulfur.
- The skill's template example (a chloroacetamide adduct) needed a hand-made C-CT-S angle. KAQ does not: C3 is a CH2
  next to a CH2, so the link angle is CT-CT-S. CT-CT-S, CT-S-2C, H1-CT-S-2C and X-S-2C-X are all in
  parm19.dat/frcmod.ff19SB. This comes from the skill's notes on the AmberTools 26.0 files, not from the manual.
- If parmchk2 still writes "ATTN, need revision" lines, the script stops. Those lines are zero placeholders that
  LEaP accepts silently (§16.1.2 p.329). Put values for them in `KAQ_attn.frcmod` and uncomment its line in
  `build_complex.leap`.

**CMAP**
- `frcmod.ff19SB_KAQ` is the manual's `frcmod.ff19SB_XXX` with XXX replaced by KAQ (LEU CMAP). It is loaded after
  the residue frcmod (§3.1.1 p.36).
- KAQ is residue 9 of 14, so it is not terminal and gets the CMAP. ff19SB applies no CMAP to terminal residues
  (§3.1.1 p.35).

**LEaP build (`build_complex.leap`)**
- **Load order:** ff19SB, then `KAQ.lib`, `KAQ.frcmod`, `KAQ_link.frcmod`, `frcmod.ff19SB_KAQ`, then
  `leaprc.water.opc`. Water goes after the protein force field (§3 p.33), and the manual strongly recommends ff19SB
  with OPC (§3.1.1 p.34).
- **The bond:** `loadPdb` numbers residues 1..N in file order (§14.6.29 p.271, §13.3 p.239). Cys145 becomes
  145 - 22 + 1 = **124**, and peptide residue 9 becomes 310 + 9 = **319**. `bond` needs both atoms in one UNIT
  (§14.6.11 p.264), so the protein and peptide are loaded from one PDB. The `pdb` stage computes these numbers from
  your file and stops if they are not 124 and 319.
- **`complex_amber.pdb`:**
  - Cys145 is renamed CYX: bare sulfur, no HG (§13.2 p.238).
  - There is a TER after each chain (§13.3 p.239).
  - Hydrogens are removed, and LEaP rebuilds them from the templates (§13.1 p.237, §14.6.29 p.271).
  - HETATM records are written as ATOM.
  - CONECT/LINK records are removed so that the only SG-C3 bond is the one from `bond`; tleap does read CONECT
    records (§13.4 p.241).
  - The stage also lists any S-S cysteine pairs, which it renames CYX and gives `bond` lines for. Add those lines
    at the `[choice]` spot. It also lists HIS residues, which LEaP makes HIE (§13.2 p.238).
- **Termini:** LEaP makes the first and last residue of each chain charged (§14.4.2 p.260, §13.3 p.239). That gives
  the peptide's free NH3+/COO- termini. Protein residues 22 and 331 also become charged ends. If those are
  truncation points of a longer protein, cap them with ACE/NME instead (§13.2 p.238-239).
- **Solvent and ions:**
  - `solvateOct complex OPCBOX 12.0` (§14.6.42 p.276). AmberTools 2026 fixed the octahedron clearance, so boxes are
    larger than with earlier versions (p.277).
  - Neutralization uses `addIonsRand ... Na+ 0` and `... Cl- 0` (§14.6.6 p.263). One "can't neutralize" warning,
    from the line whose ion has the unit's sign, is expected.
  - A salt line is included but commented out.
  - For OPC, the manual says `leaprc.water.opc` loads the Joung/Cheatham ions (§3.7 p.56). The AmberTools 26.0
    file loads the Li/Merz 12-6 set (`frcmod.ionslm_126_opc`) instead; this is from the skill's notes, not the
    manual.

## Checks

1. `make_lib.log`: head atom N, tail atom C, connect atom 2 = C3 (§14.6.20 p.266-267).
2. `build_complex.log`, all from `check complex` (§14.6.13 p.265):
   - no "Could not find ... parameter" line;
   - no long SG-C3 bond (a long bond means the residue numbers are wrong);
   - an integer total charge.

   With a parameter missing, LEaP still exits normally but saves no topology. That is from the skill's notes, not
   the manual.
3. `check_kaq.parmed`:
   - CA is type XC;
   - KAQ's net charge is 0;
   - there is exactly one C3-SG bond;
   - no zero force constants across the link;
   - phi/psi terms through KAQ's CA are zero;
   - a CMAP row has KAQ@CA as its third atom;
   - the total charge is 0.
4. Before MD, minimize with restraints. LEaP builds all hydrogens, and those on C3 next to the new bond come from
   the template geometry.

## Not in the manual

These are labelled in the files:
- the S-CH3 side-chain cap;
- residuegen with three SEP_BOND lines and a type column (from AmberTools 26's `residuegen_sample.dat`; the manual
  allows two);
- the main-chain file keywords;
- `resp -q QIN` in route B;
- antechamber's default Gaussian route line;
- `XC.parmchk`;
- the parm19.dat coverage of the link terms;
- using CYX, whose charges were fitted for disulfides, for a thioether (common practice);
- the frozen torsions;
- `kaq_prep.py` and the Open Babel step (my tooling).

## Not covered

- **Charges from several conformations:** `CONF_NUM` with concatenated ESP files (§16.4.3 p.339).
- **Side-chain torsions:** KAQ's come from generic parm19.dat terms for antechamber's CT types. ff19SB's own lysine
  side chain keeps ff14SB's QM-fitted torsions (§3.1.1 p.34, p.36). If KAQ's side-chain conformations matter, refit its
  torsions with paramfit or mdgx (chapters 17-18).
- **MD inputs** (minimization, heating, production): not requested here.
