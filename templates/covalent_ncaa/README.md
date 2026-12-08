# Peptide with a non-canonical residue covalently bound to a protein (ff19SB + OPC)

Workflow and inputs for a peptide that contains a non-canonical amino acid (NCAA) whose side chain is
covalently bonded to a cysteine of the protein target. Everything is ff19SB, including the new residue
(the manual's Scenario 2, §3.1.1 p.35-36), with OPC water. Citations are `§section p.page` of
Amber26.pdf. Steps the manual does not describe are listed under "Not in the manual" and marked in the
files.

| File | Step | What it is |
|---|---|---|
| `parametrize_ncaa.sh` | 2-7 | the commands: Gaussian input, charges, prepin, library, frcmod files, CMAP file |
| `XAA_residuegen.in` | 4, route A | residuegen input: RESP with fixed backbone charges, three caps removed |
| `XAA_resp.dat`, `XAA.mainchain` | 4, route B | respgen and prepgen inputs for the same result with the manual's programs one by one |
| `make_lib.leap` | 5 | C-alpha type XC, head/tail and link atom, saves `XAA.lib` |
| `XC.parmchk` | 6 | parmchk2 `-atc` file that makes the ff19SB C-alpha type XC known to parmchk2 |
| `XAA_link_angle.frcmod` | 6, 9 | the C-CT-S link angle that parmchk2 leaves as an ATTN zero (a `[choice]` value) |
| `build_complex.leap` | 9 | the system: loads the residue, links it to the Cys, solvates, neutralizes, saves |
| `check_ncaa.parmed` | 10 | ParmEd checks of the finished topology |

## Before you start

- Check whether the residue already has Amber parameters: ff19SB versions exist for MSE, AZF, CYF, CNX,
  ALY (`leaprc.protein.ff19SB_modAA`) and for phosphorylated residues (`leaprc.phosaa19SB`) (§3.3 p.41-42).
- The files use one worked example, residue `XAA`: 2,3-diaminopropionic acid whose side-chain amine
  carries an acetamide that has reacted with a protein Cys (a chloroacetamide adduct):
  `CA-CB-NG(HG)-CD(=OD)-CE(HE2,HE3)-SG(Cys)`. Every `[choice]` is a value of this example: residue
  name, atom names, atom numbers, link atom (`CE`), net charge (0). Atom order of the example capped
  model (the numbers in `XAA_resp.dat` and in the `-tor` example refer to it):

  | Atoms | Part | Names |
  |---|---|---|
  | 1-6 | ACE cap | CAY HY1 HY2 HY3 CY OY |
  | 7-20 | residue | N H CA HA CB HB2 HB3 NG HG CD OD CE HE2 HE3 |
  | 21-25 | side-chain cap (stands for the Cys) | SQ CQ HQ1 HQ2 HQ3 |
  | 26-27 | residue | C O |
  | 28-33 | NME cap | NT HNT CAT HT1 HT2 HT3 |

- ProPrep's Modified Amino Acid Parameterizer does the capped-model RESP fit for residues in a chain
  (§22.5.3 p.412). The manual does not say it handles a side-chain bond to another residue, so this
  template does the steps by hand.

## Steps

| # | Step | Command or file | Manual |
|---|---|---|---|
| 1 | Capped model: ACE-XAA-NME, plus a small group in place of the partner Cys (S-CH3 on `CE`); hydrogens added; unique atom names; the residue's atoms named as in your PDB | any molecule editor, from the complex geometry | caps: §16.4.3 p.338, §22.5.3 p.412; side-chain cap: not in the manual |
| 2 | Gaussian input, then run Gaussian (ESP at HF/6-31G*) | `parametrize_ncaa.sh qm` | §16.1.1 p.328 example 12; HF/6-31G(d) for the ESP: §22.5.3 p.411 |
| 3 | ac file (Amber atom types, the model's atom names) and ESP file | `parametrize_ncaa.sh fit` | §16.1.1 p.328 example 11, `-at amber` p.329; espgen §16.3.5 p.336 |
| 4 | RESP charges, backbone N/H/C/O fixed to ff19SB values, residue net charge fixed, caps removed, prepin written | route A `XAA_residuegen.in`, or route B `XAA_resp.dat` + `XAA.mainchain` | §16.4.3 p.338-339; §16.3.6 p.336-337; §16.3.4 p.335-336 |
| 5 | C-alpha type CT → XC, head N, tail C, link atom as connect2; `XAA.lib` | `make_lib.leap` | §3.1.1 p.35-36; §14.6.40 p.275-276; §14.6.37 p.273 |
| 6 | Missing parameters, against the ff19SB files (parm19.dat + frcmod.ff19SB), not the GAFF default; `-atc XC.parmchk` so that parmchk2 knows XC; a value for every ATTN line (`XAA_link_angle.frcmod`) | `parmchk2` lines in the script | §16.1.2 p.329-330; the XC file and the angle value: not in the manual |
| 7 | CMAP for the new name: copy `frcmod.ff19SB_XXX`, replace XXX with XAA (LEU CMAP) | `sed` line in the script | §3.1.1 p.36 |
| 8 | PDB: protein chain, TER, peptide chain; linked Cys named CYX; NCAA named XAA with the library's atom names; work out LEaP's residue numbers | text editor or pdb4amber | §13.2 p.238, §13.3 p.239, §13.4 p.240, §14.6.29 p.271 |
| 9 | Build: load ff19SB, the library and frcmods, then water; one `loadPdb`; `bond` the Cys SG to the link atom; check; solvate; ions; save | `build_complex.leap` | §3.1.1 p.36; §3 p.33; §14.6.11 p.264 |
| 10 | Check the topology | `check_ncaa.parmed` | §15.2.2.35-47 p.313-316 |

### Points that decide whether the system is right

- **C-alpha type.** antechamber's Amber typing gives the C-alpha type CT. ff19SB needs XC: all backbone
  terms with XC have zero phi/psi amplitude because the residue's CMAP replaces them (§3.1.1 p.35-36).
  With CT, the residue would get generic CT torsions plus the CMAP. Scenario 1 (C-alpha CX, ff14SB
  backbone terms, no CMAP, a non-standard name) is the documented alternative (§3.1.1 p.35); do not mix
  the two.
- **CMAP.** `frcmod.ff19SB_XAA` is applied by residue name, so the name in it, in `XAA.lib` and in the
  PDB must be the same (§3.1.1 p.36). Load it after the residue's frcmod, as in the manual's order.
- **Zeroed backbone torsions.** The residue frcmod must not bring back phi/psi terms with XC: parm19.dat
  still has them with non-zero amplitudes and frcmod.ff19SB zeroes them, so a frcmod loaded later with
  non-zero values would override the zeros (§3.1.1 p.36: "Ensure the amplitudes of the phi/psi
  dihedrals are zeroed"). Run parmchk2 without `-a Y`, which would print all parameters (§16.1.2 p.329).
- **parmchk2 reference.** By default parmchk2 compares against gaff.dat (§16.1.2 p.329). With Amber atom
  types that marks almost every term as missing and writes GAFF-derived values under Amber type names,
  which then override ff19SB for the whole protein. Always pass `-p $AMBERHOME/dat/leap/parm/parm19.dat
  -afrc $AMBERHOME/dat/leap/parm/frcmod.ff19SB` (§16.1.2 p.330), the two files `leaprc.protein.ff19SB`
  loads. parmchk2's own atom type file has no XC, so the run on the residue also needs
  `-atc XC.parmchk` (see "Not in the manual").
- **Charges.** The residue's own atoms sum to its net charge (0 here); the caps are fitted with it and
  then deleted. Backbone N, H, C, O are fixed to the ff19SB values in amino19.lib: N -0.4157, H 0.2719,
  C 0.5973, O -0.5679. The manual's residuegen and respgen examples use N -0.4175 (§16.3.6 p.337,
  §16.4.3 p.339); amino19.lib has -0.4157, which the files use.
- **Atom names.** LEaP matches PDB atoms to the library by name and builds missing atoms, such as
  hydrogens, from the template (§14.6.29 p.271). The ac file gets the model's names from the model
  PDB atom by atom (`-a ... -fa pdb -ao name`, §16.1.1 p.328), so name the residue's atoms in the
  model as in your PDB, and keep the atom order with `-seq n` in both antechamber steps: by default
  antechamber may change the order (§16.1.1 p.327), which would put names, and the atom numbers of
  route B, on the wrong atoms. Hydrogens LEaP builds next to the new bond come from the template
  geometry, so minimize with restraints before MD.
- **LEaP residue numbers.** `loadPdb` numbers residues 1, 2, 3... in file order, whatever the PDB
  says (§14.6.29 p.271; §13.3 p.239 gives residues 30-110 becoming 1-81). Example: protein residues
  5-260 (256 residues, no gaps), then the peptide numbered from 1: Cys87 is LEaP residue 87 - 5 + 1
  = 83, and peptide residue 4 is 256 + 4 = 260, so `bond complex.83.SG complex.260.CE`. pdb4amber
  writes a renumbered PDB (1 to N) and a `_renum.txt` table (§13.4 p.240). A gap in the numbering
  shifts everything after it; `check` then reports the link as a long bond (§14.6.13 p.265).
- **One unit, separate chains.** `bond` needs both atoms in the same UNIT (§14.6.11 p.264): load protein
  and peptide from one PDB. Put a TER record between the chains; without it `loadPdb` bonds the last
  protein residue to the first peptide residue (§14.6.29 p.271; §13.3 p.239).
- **The Cys.** Name it CYX so it has no HG and keeps a bare sulfur (§13.2 p.238; §14.4.2 p.260 for S-S
  bridges).

## Not in the manual (labelled in the files)

- The side-chain cap: an S-CH3 group in place of the Cys, so the RESP fit sees a sulfur on `CE` and
  parmchk2 sees the C-S link terms. The manual describes caps only at the backbone ends (ACE/NME).
- residuegen with three SEP_BOND lines: the manual says SEP_BOND "must show up no more than two times"
  (§16.4.3 p.339). AmberTools 26's `$AMBERHOME/dat/antechamber/residuegen_sample.dat` says "SEP_BOND may
  appear multiple times", adds a type column (1 N-terminal, -1 C-terminal, 0 neither) and the
  `ATOM_TYPE_SET` keyword, and the AmberTools 26.0 residuegen program reports an error only when more
  than one SEP_BOND has type 1 or -1 (read from the program). Route B gives the same result with
  programs and flags from the manual.
- The main chain file keywords (`HEAD_NAME`, `TAIL_NAME`, `MAIN_CHAIN`, `OMIT_NAME`, `PRE_HEAD_TYPE`,
  `POST_TAIL_TYPE`, `CHARGE`): from `$AMBERHOME/dat/antechamber/mainchain_sample.dat`, which the manual
  points to (§16.3.4 p.335) without listing them.
- `resp ... -q QIN` in stage 1 of route B: the manual says respgen writes QIN when charges are fixed
  (§16.3.6 p.336) but its resp example has no fixed charges. AmberTools 26.0 residuegen runs resp this
  way (read from the program).
- antechamber's default Gaussian keyword line, read from the AmberTools 26.0 program:
  `#HF/6-31G* SCF=tight Test Pop=MK iop(6/33=2) iop(6/42=6) opt`; with `-gv 1` it adds `iop(6/50=1)`
  for the gesp file. The manual only says example 12 uses "the default keyword" (§16.1.1 p.328). The
  `opt` means a full optimization: freeze phi/psi with `-tor` if the backbone should keep the complex
  geometry (option text only, §16.1.1 p.326). The manual does not show how `-tor` appears in a gcrt
  file: check the `.com`; Gaussian's own syntax for this is `opt=ModRedundant` plus one `D i j k l F`
  line per torsion after the coordinates (Gaussian, not Amber).
- CYX for a thioether: the manual names CYX for disulfides; the same residue (bare S, charges fitted for
  S-S) is common practice for an S-C link.
- `XC.parmchk`: parmchk2's type file (PARMCHK.DAT of AmberTools 26.0) has no XC, and parmchk2 then stops
  with "Atom type of XC does not exist in PARMCHK.DAT" (seen in a test with AmberTools 26.0). The file
  declares XC equivalent to CT in PARMCHK.DAT's own format, as that file does for 2C, 3C and C8; the
  manual lists `-atc` only by name (§16.1.2 p.330).
- Parameter coverage, read from the AmberTools 26.0 files: parm19.dat has XC copies of the CT terms that
  the standard residues use, not every term a new side chain needs (the example needs XC-CT-N, which
  parmchk2 then takes from CT-CT-N). The Cys side of a thioether (S-CT bond, CT-S-2C, XC-2C-S,
  H1-CT-S-2C, X-S-2C-X) is in parm19.dat/frcmod.ff19SB. The example's C-CT-S angle (CD-CE-SG) is in
  neither, and parmchk2 finds no analog: it writes zeros marked ATTN, which LEaP accepts without a
  message. `XAA_link_angle.frcmod` gives it gaff2's c -c3-ss values (63.12 kcal/mol/rad², 109.82°), a
  `[choice]`: compare the angle with CD-CE-SQ in the QM-optimized model, or use parm19.dat's CT-CT-S
  (50.0, 114.70). It is loaded after `XAA_link.frcmod`, and the value loaded later wins (LEaP practice,
  not in the manual; confirmed in a test build with AmberTools 26.0). For a CH2-CH2-S link (acrylamide
  adducts) CT-CT-S is present.
- If LEaP still reports missing parameters, parmchk2 also reads a LEaP log (`-f leaplog`, §16.1.2
  p.330); the manual names the format without describing it.

## Checks after building

1. `make_lib.log`: `desc XAA` shows the head atom N and the tail atom C (§14.6.20 p.266).
2. `XAA.frcmod`, `XAA_link.frcmod`: every "ATTN, need revision" line has a value in a frcmod loaded after
   it (zero values can stop later programs, §16.1.2 p.329, and LEaP accepts them without a message); no
   phi/psi term with XC.
3. LEaP log of `build_complex.leap`: `check complex` shows no long bond (a long SG-CE bond means wrong
   residue numbers), no "Could not find ... parameter" line, and an integer total charge (§14.6.13
   p.265). With a parameter missing, LEaP still exits normally but writes an empty topology ("Parameter
   file was not saved"). One "can't neutralize" warning, from the `addIonsRand` line whose ion has the
   unit's sign, is expected (AmberTools 26.0 test build of this example: Errors = 0, Warnings = 1).
4. `parmed -p complex_solv.parm7 -i check_ncaa.parmed` (§15.2.1 p.296).
5. `python3 scripts/check_input.py --kind tleap build_complex.leap` from the skill folder.

## Not covered

- An NCAA at a chain end: ff19SB applies no CMAP to terminal residues and uses aminont12/aminoct12
  (§3.1.1 p.35); a terminal NCAA needs its own N- or C-terminal residue.
- A link to Lys, His, Ser, Tyr or another residue: the partner then also needs a modified residue
  (without the hydrogen it loses).
- An NCAA that is not the linking residue (for example a peptide Cys forms an S-S bond to the protein):
  two caps only, so residuegen as in the manual's example (§16.4.3 p.339), and both Cys as CYX with one
  `bond` line.
- Charges from several conformations (`CONF_NUM`, concatenated ESP files, §16.4.3 p.339) and refitting
  new torsions (ProPrep's optional refinement, §22.5.3 p.411; paramfit and mdgx, chapters 17-18).
