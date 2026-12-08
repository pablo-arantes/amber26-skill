# Testing

The skill was tested in two ways in December 2026:

1. [Templates run with AmberTools 26](#templates-run-with-ambertools-26-december-2026): the files in
   `templates/` were run with the real programs on small test systems, and what failed was fixed.
2. [Eval cases](#eval-cases-claude-with-and-without-the-skill): Claude answered the five test prompts in
   `evals/` with and without the skill, and each answer was graded against the case's checks. The
   prompts, outputs, grades and a review page are in `testing/2026-12-08-evals/`.

## Templates run with AmberTools 26 (December 2026)

Machine: macOS 14 on Apple silicon, AmberTools 26 installed with conda (package `ambertools-dac` 26.0.0:
tleap of AmberTools 26.0, ParmEd 4.3.1, CPPTRAJ V7.6.2, sander 26.0, MMPBSA.py 14.0). That install has no
pmemd, so sander and sander.MPI ran the MD inputs. The runs were short (hundreds of steps): the point was
that each program accepts the input and does what the comments say, not production statistics.

Test systems:

- protein-ligand: T4 lysozyme L99A with benzene (PDB 181L); ligand charges AM1-BCC, GAFF2 (antechamber, parmchk2)
- protein-DNA with Mg2+: engrailed homeodomain dimer on 21-bp DNA (PDB 1HDD), Mg2+ with the 12-6 and 12-6-4 sets
- membrane: a 48-POPC bilayer from packmol-memgen
- covalent non-canonical residue: the `covalent_ncaa/` example (XAA on a Cys) in a small test complex

| Template | Programs | Result after the fixes |
|---|---|---|
| `tleap/protein_ligand.leap` | tleap, ante-MMPBSA.py | 0 errors, net charge 0; dry topologies from ante-MMPBSA.py |
| `hmr/hmr.parmed` | ParmEd | hydrogen masses repartitioned, water untouched, total mass unchanged |
| `md/01_min.in` to `md/04_prod_npt_hmr.in` | sander, sander.MPI | exit 0; 4 fs with the HMR topology |
| `mmpbsa/mmpbsa_gb_pb.in`, `mmpbsa/mmpbsa_decomp.in` | MMPBSA.py | GB, PB and per-residue runs, no internal-potential warning |
| `cpptraj/strip_autoimage.cpptraj`, `cpptraj/analysis.cpptraj` | cpptraj | exit 0; each mask selects the expected atoms |
| `tleap/nucleic_acid.leap`, `tleap/check_topology.parmed` | tleap, ParmEd | 0 errors; XC alpha carbons, OL24 DG chi, Mg2+ 12-6 and 12-6-4 (`add12_6_4`) as the comments say |
| `tleap/membrane.leap`, `md/04_prod_npt_membrane.in` | packmol-memgen, tleap, sander.MPI | exit 0, also with both commented barostat alternatives |
| `covalent_ncaa/` | antechamber, prepgen, parmchk2, tleap, ParmEd, sander.MPI | 0 errors; XC terms and the link angle checked with ParmEd; 200-step minimization |
| `gamd/*.in`, `ti/ti_relative_softcore.in` | pmemd, pmemd.cuda | not run: no pmemd in that install |

What the first run found, and what changed (pull request #1):

- `covalent_ncaa/`: parmchk2 stopped with "Atom type of XC does not exist in PARMCHK.DAT", so the residue's
  XC-CT-N angle was missing and LEaP wrote an empty topology; parmchk2 also left the C-CT-S link angle at zero
  ("ATTN, need revision"). Now an `-atc` file maps XC to CT, and `XAA_link_angle.frcmod` gives the link angle.
- `addIonsRand ... Na+ 0` left a positive complex charged: the templates now have both `Na+ 0` and `Cl- 0`.
- A fixed box crashed sander on a packmol-memgen bilayer: `membrane.leap` now uses `setBox ... centers`.
- `print_res="1-300"` stopped MMPBSA.py on a smaller complex; residue ranges in cpptraj masks caught the ligand.
- MMPBSA.py printed "INCONSISTENCIES EXIST WITHIN INTERNAL POTENTIAL": the receptor topology LEaP saved on its
  own had 6 impropers with the atoms in another order than in the complex. Topologies from ante-MMPBSA.py fixed it.

Not run: the GaMD and TI inputs (pmemd), the RESP step of `covalent_ncaa/` (it needs Gaussian output; AM1-BCC
charges stood in), and tools the test machine lacked (reduce, Open Babel).

## Eval cases: Claude with and without the skill

Each folder in `evals/` holds a request a user might write (`prompt.md`) and one check per file in
`graders/`. Each prompt went to Claude once with the skill and once without it, and every check was
graded on the answer.

| Case | What it asks for | Checks | With the skill | Without |
|---|---|---|---|---|
| `tleap-protein-dna-mg` | tleap script: protein, 20-bp DNA and two Mg2+ with ff19SB, OPC and 150 mM NaCl | 9 | 9 | 6 |
| `mmpbsa-gb-pb-decomp` | MMPBSA.py input: GB and PB at 150 mM with per-residue decomposition | 7 | 7 | 7 |
| `review-gpu-production-mdin` | review of a pmemd.cuda production input with planted mistakes | 9 | 9 | 7 |
| `gamd-dual-boost-hmr` | dual-boost GaMD input for pmemd.cuda at 4 fs with HMR, and how to restart it | 9 | 9 | 8 |
| `covalent-peptide-ncaa` | parameters and tleap input for a peptide whose non-canonical residue is bonded to a Cys | 10 | 10 | 8 |
| **Total** | | **44** | **44** | **36** |

How the runs were made:

- Model: Claude Opus 5.5 (`claude-opus-5-5`), one run per case and configuration.
- With the skill (8 December 2026): this repository at commit `a91e577`, with `references/` built from
  Amber26.pdf. `evals/` and `tools/` were left out of the copy the runs could read, so they could not see the
  checks.
- Without the skill: the same prompts and no skill. These runs are from 5 December (four cases) and
  6 December (the covalent case) and were not repeated: the prompts have not changed, and a run without the
  skill does not depend on the skill's version.
- Grading: Claude read each output and decided every check, quoting its evidence in `grading.json`. Only the
  tleap checks changed after the runs without the skill: 02 and 03 were reworded once the AmberTools 26 data
  files showed that `leaprc.water.opc` already loads `frcmod.ionslm_126_opc`, and 09 (the OL24 and ff19SB load
  order) was added. That baseline was graded again on those three.

What the runs without the skill missed:

- tleap: DNA OL21 instead of the recommended OL24, so no fix for the OL24 and ff19SB load order; Mg2+ from
  `frcmod.ions234lm_1264_opc`, a file AmberTools 26 does not have.
- review: did not say that pmemd.cuda does not support `vlimit`, and did not add `netfrc=0` in `&ewald` for
  the restrained run.
- gamd: `ntave = 500000`, about 5.4 times the atom count, where the manual suggests about four times.
- covalent: no copy of `frcmod.ff19SB_XXX` for the new residue (it copied the LYS CMAP block into a file of
  its own), and no parmchk2 against the ff19SB parameter files (it wrote its own script to find analogue
  parameters).
- mmpbsa: nothing. This case does not tell the two apart.

Limits: with one run per configuration, 44 against 36 is indicative, not a measured rate. The time and token
figures in `benchmark.md` compare runs from different days. The checks test what an answer says and writes;
none of these outputs was run with AmberTools.

Files in `testing/2026-12-08-evals/`:

- `review.html`: download it and open it in a browser (GitHub shows its source). The Outputs tab has each
  prompt, the output files and the grades; "Previous output" there is the answer with the skill from the
  first round (5-6 December), before the AmberTools fixes. The Benchmark tab has pass rates, time and tokens.
- `benchmark.md`, `benchmark.json`: the summary, with notes.
- `<case>/eval_metadata.json`: the prompt and the checks.
- `<case>/with_skill/`, `<case>/without_skill/`: `outputs/` (what Claude wrote), `grading.json` (each check,
  passed or not, with the evidence) and `timing.json` (tokens and seconds).

To run the cases yourself with Claude Code (v2.1.269 or later), build the references, then run
`claude plugin eval . --allow-tools Write,Edit,Bash` from the skill folder. These are billed model runs.
