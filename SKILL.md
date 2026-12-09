---
name: amber-md
description: Exact, version-correct help with Amber26 and AmberTools26 molecular dynamics, built from the Amber 2026 Reference Manual (searchable Markdown, a database of every documented flag and command with defaults, input templates and an input checker). Use it for any Amber task, such as sander or pmemd/pmemd.cuda mdin files (&cntrl, &ewald, &wt, restraints), tleap/LEaP system building (ff19SB, OL24, OL3, lipid21, GAFF2, OPC, ions), antechamber, ParmEd and HMR, GaMD/LiGaMD and other enhanced sampling, TI/FEP, REMD, umbrella sampling, constant pH, QM/MM, MMPBSA.py, cpptraj analysis and Amber error messages. Use it whenever the user mentions Amber, AmberTools, pmemd, sander, tleap, cpptraj, MMPBSA, parmed, prmtop/parm7, inpcrd/rst7 or mdin, or asks what an Amber flag does, what its default is, or whether an Amber input is right, even if they do not mention the manual.
---

# amber-md: the Amber26 Reference Manual as a working tool

This skill works from the whole Amber 2026 Reference Manual (Amber26 / AmberTools26, PDF pages
15-1102), converted to Markdown in `references/` when the skill is built, plus tools to find things
in it, templates to build inputs from, and a checker for inputs. It is written for people who run MD
and enhanced sampling (GaMD and its relatives) on protein-ligand and protein-nucleic acid systems,
want exact flags and inputs that run, and do not need the basics explained.

Paths below are relative to this skill's folder (`SKILL_DIR`). The scripts need only Python 3.

| Path | What it is |
|---|---|
| `references/NN_*.md` | the manual, one file per chapter (large chapters split), 64 files, about 835k tokens: never load a whole file |
| `references/flags.json` | 3,608 entries: every documented variable, option and command, with default, values, units, section and page |
| `references/INDEX.md` | every file and every numbered heading with its line number and PDF page |
| `references/keywords.md` | topics and tasks mapped to the sections that cover them |
| `references/manual_index.tsv` | the manual's printed index, located in the reference files |
| `scripts/lookup.py` | look up a name in flags.json |
| `scripts/check_input.py` | check an mdin, MMPBSA.py, restraint, LEaP or cpptraj input against the manual |
| `templates/` | inputs for the usual workflows, every line cited; `templates/README.md` lists them |
| `docs/conversion-report.md` | what the conversion could not reproduce exactly (equations, tables, figures) |

If `references/flags.json` is missing, the manual has not been converted yet. Tell the user to build
it once from their own copy of Amber26.pdf, as the skill's README says
(`python3 tools/build_references.py /path/to/Amber26.pdf` in the skill's source folder), and until
then say that flags and defaults are not checked against the manual.

## Ground rules

These exist because a plausible-looking but wrong flag or default costs the user a failed or, worse,
a silently wrong simulation.

1. **The manual decides flags, defaults, units and allowed values.** Look each one up, even familiar
   ones: names, defaults and engine support change between Amber versions, and memory of older
   versions is the most common source of error. Never invent a variable, a value or a default.
2. **When the manual does not cover something, say so** ("the Amber26 manual does not document X").
   If general knowledge helps, give it, labelled as general knowledge and not the manual.
3. **Cite the section and PDF page** (`§26.3.6 p.529`) for each manual fact you rely on, so the user
   can check it. lookup.py prints them, and `<!-- page N -->` markers give them while reading.
4. **Keep sources apart:** the manual (cite it), the user's own protocol files (say so), and your own
   judgment or common practice (say so). If a user's protocol and the manual disagree, point out the
   conflict and ask which to follow. Do not quietly pick one.
5. **Be direct.** Answer with the flag, value or file first. Skip textbook background unless asked.

## Workflow

### 1. Find where the manual covers it

- **A variable, option or command:**
  `python3 SKILL_DIR/scripts/lookup.py NAME` prints every documented entry with that name: the
  program and namelist, section, page, `file:line`, default and values. Narrow it with
  `-c '&cntrl'` (namelist or context), `-p` (program; `-p pmemd` and `-p sander` include the mdin
  namelists both read) or the `cpptraj:rms` shorthand.
  `-s "monte carlo barostat"` searches descriptions, `--list -c '&ewald'` lists a namelist, and
  `--programs` lists programs. A misspelled name gets the closest documented names, which is also
  how to tell that a name does not exist.
- **A topic or task:** `grep -n -i 'gamd\|boost' SKILL_DIR/references/keywords.md`.
- **A section number:** `grep -n ' 27.1.9 ' SKILL_DIR/references/INDEX.md`.
- **A term from the printed index:** `grep -i '^umbrella' SKILL_DIR/references/manual_index.tsv`.
- **File names, error messages, anything else:** `grep -n` across `references/*.md`. Force-field
  files are greppable by name (`frcmod.ionslm_126_opc`, `leaprc.lipid21`).

### 2. Read the section, not just the entry

The flags.json description is the manual's sentence for that entry. Conditions, exceptions and
engine limits are often in the paragraphs around it. Read about 60-150 lines from the cited line
(Read with offset and limit, or `sed -n`). For anything meant to run on GPUs, also read §24.6.1
(`references/24_pmemd.md`). When lookup.py returns several entries for a name, make sure you use
the one for the right program, namelist and feature.

### 3. Build inputs from the templates

`templates/README.md` lists them: tleap (protein-ligand, then ante-MMPBSA.py topologies, nucleic acids,
membranes), a peptide with a non-canonical residue covalently bound to a protein (charges, library,
frcmod files, CMAP and the LEaP build in `templates/covalent_ncaa/`), ParmEd HMR, minimization,
heating, NPT equilibration, production (2 fs, 4 fs HMR, membrane), GaMD dual boost, LiGaMD_Dual,
softcore TI, MMPBSA.py (GB/PB, decomposition) and cpptraj (imaging and stripping, analysis). Copy
one and set each value marked `[choice]` for the user's system. A `[choice]` value is a typical
setting or the value from a manual example, never a manual default unless the comment says so. Keep
or trim the citation comments as the user prefers: mdin takes `!` comments, LEaP and cpptraj take
`#`, MMPBSA.py takes `#` only at the start of a line.

If the user has their own protocol files for the task, start from them, say they are the user's
protocol, and still check them against the manual: name each conflict (for example a GROUP restraint
block that ntr=0 switches off, ntx=7, ff19SB with TIP3P) and ask which to follow before changing
anything.

### 4. Check every input before handing it over

```
python3 SKILL_DIR/scripts/check_input.py --engine pmemd.cuda --prmtop sys.parm7 --inpcrd sys.rst7 prod.in
python3 SKILL_DIR/scripts/check_input.py mmpbsa.in
python3 SKILL_DIR/scripts/check_input.py --kind tleap build.leap      # or --kind cpptraj
```

The kind (mdin, mmpbsa, disang, other Fortran namelist programs, cpptraj, tleap) is detected, or
set with `--kind`. With `--engine` it applies that engine's limits (GPU features, GaMD engines, TI
on GPUs). `--prmtop` lets it check hydrogen masses for a 4 fs time step and the box. `--box a,b,c`
works without a coordinate file. `--json` gives machine-readable output.

- **ERROR**: contradicts the manual (unknown or misspelled variable, value outside the documented
  set, an unsupported feature for the engine, a rule such as ntx=5 with irest=1). Fix it.
- **WARN**: allowed but probably not what was meant (ntt=3 without gamma_ln, a command the manual
  does not document). Fix it or tell the user why it stays.
- **NOTE**: worth knowing (pass -ref for restraints, dt=0.004 needs HMR).

The exit status is 1 when there is any ERROR. Give the user the findings that matter, not the raw
dump. When no code execution is available, do steps 1-2 with grep and Read, and check the input by
hand against the sections you read.

## Reading the reference files

- `<!-- page N -->` starts PDF page N. A paragraph that crosses a page break sits before the marker.
- Flag lists keep the manual's convention: `**flag**` is a "common" option (bold in the PDF),
  `` `flag` `` is any other. Values are nested lists (`= 0`, `= 1`).
- A code block that crosses a page break is split: closing fence, page marker,
  `<!-- code block continues -->`, opening fence. Join the two parts before using the code.
- **Quotes:** the manual's sample inputs print typographic quotes (’ ’ and “ ”), and the
  reference files keep them as printed. Amber programs need ASCII `'` or `"`. Always write ASCII
  quotes; check_input reports typographic quotes as ERROR.
- **Equations** (about 300) are flagged `> **[Equation, PDF p.N; auto-extracted, check PDF]**` and
  their text is flattened. Do not quote one as exact. Describe it in words, or transcribe it from the
  PDF page when the user asks and the PDF is available.
- Figures are replaced by `*[Figure omitted; see PDF page N]*`. Some complex tables are flattened;
  `docs/conversion-report.md` says where.
- Cited works are in `references/99_bibliography.md` by number (`[449]`).
- A few typos are printed that way in the PDF and kept (e.g. "fcedureor" in §4 p.72, "combinedcrd"
  in §38.8.2 p.754). Read past them; do not repeat them in inputs.

## Facts that are easy to get wrong

Each is verified in the manual and easy to get wrong from memory or from older Amber versions. Cite
them when you use them.

**mdin (sander and pmemd)**
- `irest=1` requires `ntx=5` (§23.6.2 p.434).
- `ntt=3` with the default `gamma_ln=0` is the same as `ntt=0`; the manual suggests about 2-5 ps⁻¹
  (§23.6.7 p.438, p.440). Its GaMD samples omit gamma_ln (§26.3.8), so add it.
- `ntr=1`: set `netfrc=0` in `&ewald` for MD (§23.6.4 p.436); minimization sets it itself
  (§23.7.2 p.464). Reference coordinates come from `-ref` (§23.2 p.429).
- `cut` defaults to 8.0 with igb=0 and 9999.0 with igb>0 (§23.7.1 p.459).
- `dt` up to 0.002 with SHAKE; up to 0.004 only with hydrogen mass repartitioning (§23.6.6 p.437).
  ParmEd `HMassRepartition` defaults to 3.024 Da and skips water unless `dowater` (§15.2.2.25
  p.311). OPC3-pol water uses `frcmod.opc3pol_HMR4fs` in LEaP and must not get `dowater`
  (§3.7.1.1 p.58).
- `barostat=1` Berendsen (default), `2` Monte Carlo (§23.6.8 p.441). `ntp=2` needs an orthogonal
  box; `ntp=3` needs `csurften>0`; csurften needs ntb=2, ntp=2 or 3 and an orthogonal box
  (§23.6.8 p.441-442).
- `vlimit` defaults to 20 on CPUs and is not supported on GPUs (§23.6.7 p.440, §24.6.1 p.506).
- The manual says the first character of each namelist line must be a blank (§23.6 p.432), yet many
  of its samples start in column 1; check_input only notes it.

**pmemd and GPUs**
- pmemd takes sander's command line plus `-l` and `-gpes` (§24.4 p.504). `ntwr` defaults to
  nstlim (§23.6.3 p.435; for pmemd also §24.4 p.504). Run line (§24.6.5 p.509):
  `pmemd.cuda -O -i mdin -o mdout -p prmtop -c inpcrd -r restrt -x mdcrd`.
- pmemd.cuda does not support: ibelly ≠ 0; igb ≠ 0 with cut below the system size; nmropt > 1
  (nmropt=1 only without force-field parameter changes: umbrella restraints, Jarzynski and TEMP0
  ramps are fine, VDW variation is not); nrespa ≠ 1; imin=1 with MPI; es_cutoff ≠ vdw_cutoff;
  order > 4; iemap > 0; vlimit (§24.6.1 p.505-506).
- Box: under 3 x the nonbonded cutoff in any direction is unsafe on GPUs and is trapped (§24.6 p.505).
- Output intervals: not below 100 (except 0), ideally 1000 or more; NTWR above 100000 or the
  default (§24.6.6 p.509). NPT on GPUs: prefer barostat=2 (§24.6.6 p.510).

**GaMD and relatives (§26.3.6 p.527-530)**
- Runs in pmemd, pmemd.MPI, pmemd.cuda and pmemd.cuda.MPI, not sander. LiGaMD, Pep-GaMD, PPI-GaMD
  and LiGaMD3 run in serial pmemd.cuda only.
- `ntave` about 4 x the number of atoms; `ntcmdprep`, `ntcmd`, `ntebprep` and `nteb` must be
  multiples of it. `irest_gamd=1` reads `gamd-restart.dat`. `gamd.log` is written every ntwx steps
  (`-gamd` renames it).
- `ntave` is one &cntrl variable with two documented roles: the running-average printout (default 0,
  §23.6.3 p.434) and the GaMD averaging window (default 50,000 for GaMD, "already used in Amber",
  §26.3.6 p.529). The GPU tips say to avoid ntave ≠ 0 (§24.6.6 p.510) and do not discuss GaMD,
  which needs it.

**Free energies**
- TI: `icfe`, `clambda` (§27.1.4 p.555); `ifsc`, `scalpha` 0.5 (§27.1.6 p.559); `timask1/2`,
  `scmask1/2` (§27.1.4.2 p.556, §27.1.6.2 p.560); MBAR with `ifmbar`, `mbar_states`, `mbar_lambda`;
  the `bar_*` options are deprecated (§27.1.9 p.574); GPU TI options `gti_*` (§27.1.7).
- MMPBSA.py (§40.3.1): igb 1, 2, 5, 7, 8 or 66 (default 66); `idecomp` has no default and needs
  sander; `#` comments only at the start of a line; commas between variables; a name may be
  shortened to any unique prefix of at least 4 characters (p.953). All topologies need the same
  charges, force field and PBRadii (§40.2.1 p.951): mbondi2 for igb 2 or 5, bondi for 7, mbondi3
  for 8, mbondi for 1 (§14.6.40 p.274). Make the dry complex, receptor and ligand topologies with
  ante-MMPBSA.py from the solvated one (§40.2.2 p.951-952), not with separate `saveAmberParm`
  calls: in the AmberTools 26.0 test LEaP ordered some receptor improper atoms differently from
  the complex, which gives "INCONSISTENCIES EXIST WITHIN INTERNAL POTENTIAL" (results "generally
  useless", §40.3.5 p.963; the ordering issue is not in the manual). The printed `strip_mask`
  default (":WAT:CL:CIO:CS:IB:K:LI:MG:NA:RB", p.954) lists CL and NA: set strip_mask to the
  residue names in the topology.

**LEaP and force fields**
- Recommended: ff19SB (protein), OL24 (DNA), OL3 (RNA), GLYCAM_06j, lipid21, gaff2; water is "more
  variable" (§3 p.33). The manual strongly recommends ff19SB with OPC (§3.1.1 p.34). Load the water
  model after the protein force field (§3 p.33-34). Proteins with nucleic acids: only the
  recommended combination, or OL21 for DNA (§3 p.33).
- Ions: the manual says `leaprc.water.opc` (and tip3p, spce, tip4pew) loads Joung/Cheatham monovalent
  ions and divalent ions need a frcmod (§3.7 p.56). The AmberTools 26.0 files differ (say so when it
  matters): `leaprc.water.opc` loads `frcmod.ionslm_126_opc` (Li/Merz 12-6, -1 to +4, Mg2+ CM set);
  tip3p, spce and tip4pew load Joung/Cheatham plus `frcmod.ions234lm_126_<water>` (+2 to +4). Mg2+ is
  residue MG, atom MG, type Mg2+ in `atomic_ions.lib`. The 12-6 normal usage set is the manual's
  choice for normal MD; the 12-6-4 set (`frcmod.ionslm_1264_opc`, also replaces Na+/Cl-) needs ParmEd
  `add12_6_4` with all ion residues in one mask, PME only (§3.8 p.59-60, §15.2.2.6 p.299, §23.7.1 p.460).
  Not with ff19SB or ff15ipq: the manual says 12-6-4 parameters are incompatible with them (developed
  and validated with ff14SB; ProPrep skips them for these force fields, §22.8.1 p.422). §3.8 does not
  say so, so mention it. Proteins with nucleic acids need ff19SB (§3 p.33): use a 12-6 set there.
- LEaP documents 49 commands (§14.6); there is no `charge` command in the manual. `#` comments are
  allowed after commands (§14.7 p.280).
- Ions: `addIonsRand` needs solvent already present (§14.6.6 p.263), so add Mg2+ or other ions with it
  after solvation; `addIons` places them by the electrostatic potential and is meant to run before
  solvation (§14.6.5 p.262). With 0 ions, ion1 must be opposite in charge to the unit (§14.6.6
  p.263); otherwise LEaP adds nothing and only warns (AmberTools 26.0, not the manual).
- Which of two loaded parameter files wins is not in the manual (§15.1.3 p.289 says only that frcmod
  parameters overwrite the `.dat` defaults). The later-loaded file wins: AmberTools'
  `leaprc.water.tip3p` relies on it and the Amber "Fundamentals of LEaP" tutorial says so; label it
  as not from the manual.
- Load order with nucleic acids (AmberTools 26.0 files, not the manual): `leaprc.DNA.OL24` begins with
  `source oldff/leaprc.ff14SB`, so after ff19SB it replaces the ff19SB residue templates (loadOff
  overwrites, §14.6.27 p.270). `parm10.dat` (RNA.OL3, OL21, bsc1) and `parm19.dat` redefine the DNA
  chi OS-CT-N*-CK/CM and parm10 resets ff19SB's S/SH/HS LJ. Use OL24 → OL3 → ff19SB →
  `loadAmberParams ff-nucleic-OL24.frcmod` → water (`templates/tleap/nucleic_acid.leap`) and verify
  with `templates/tleap/check_topology.parmed`.
- New or non-canonical amino acids with ff19SB (§3.1.1 p.35-36): C-alpha type XC (antechamber's Amber
  typing gives CT), zero phi/psi amplitudes, and a copy of `frcmod.ff19SB_XXX` with XXX replaced by
  the residue name, loaded after the residue's frcmod (LEU CMAP); Scenario 1 (CX, ff14SB backbone
  terms, a non-standard name, no CMAP) is the alternative. Charges: RESP on an ACE/NME-capped model
  with the backbone charges fixed, caps removed (residuegen, §16.4.3 p.338-339). Run parmchk2 with
  `-p parm19.dat -afrc frcmod.ff19SB`, not its gaff.dat default (§16.1.2 p.329-330), plus `-atc` with
  an XC = CT entry, because PARMCHK.DAT has no XC (`templates/covalent_ncaa/XC.parmchk`; not in the
  manual). Give every "ATTN, need revision" line a value in a frcmod loaded later: LEaP takes the
  zeros silently. `bond` needs both atoms in one UNIT and takes LEaP's residue numbers, 1..N in file
  order (§14.6.11 p.264, §14.6.29 p.271). Covalently linked residues: `templates/covalent_ncaa/` (its
  README lists what is not in the manual).
- Lipids: older advice was the Berendsen barostat with a 10 Å cutoff; with the Monte Carlo barostat,
  use an LJ force switch, `fswitch` (§3.6 p.54, §23.7.1 p.459).

## Errors in the manual's own samples

When a user copies a manual example, check it for these, because each breaks or misleads:

- Typographic quotes in sample inputs (throughout): write ASCII quotes.
- Comments in parentheses with no comment character: the sander examples (§23.3 p.431), the EMAP
  cryo-EM sample (§32.1 p.699) and LEaP examples (§3.7 p.56: `WAT = OPC (residues named WAT ...)`,
  the methanol example). Delete them or make them `!` (mdin) or `#` (LEaP) comments.
- REMD samples (§27.4.3.1 p.581, §27.4.3.4 p.582): irest=1 without ntx=5, and ntwx given twice.
- EMAP cryo-EM sample (§32.1 p.699): ntb given twice.
- QM/MMGBSA sample (§40.3.1 p.959): `qmcharge` is ambiguous; the documented names are
  `qmcharge_com`, `qmcharge_lig` and `qmcharge_rec`.
- GTFE sample (§4.3.1 p.79): `ntwr =` has no value (cut off in the PDF).
- cpptraj: `combinedcrd` (§38.8.2 p.754) should be `combinecrd`; the gist sample (§38.12.38 p.841)
  wraps a line without the `\` continuation.
- LiGaMD3 snippet (§26.3.8 p.533): a missing quote.
- GaMD samples (§26.3.8): ntt=3 with no gamma_ln (see above).

## Answers

- For an input request, give the complete file, ready to run, then the command line to run it.
  Mark the values the user must choose, use ASCII quotes, and run check_input on it first.
- For a flag question, give the default, the allowed values and the condition that matters, with
  section and page.
- For an error message, grep the manual for the message or the variable it names before
  suggesting causes. Say when the manual does not mention it.
- Keep it short; add the citation, not the background.
