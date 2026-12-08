# amber-md

A Claude skill for Amber26 and AmberTools26 molecular dynamics. Once built, it gives Claude the Amber26
Reference Manual as searchable Markdown with section and page citations, a lookup for every documented
variable and command (3,608 entries, with defaults and allowed values), a checker for mdin, MMPBSA.py,
restraint, LEaP and cpptraj inputs, and cited templates for the usual MD, GaMD, free-energy and
analysis workflows.

**The manual's text is not in this repository.** The Amber26 Reference Manual is the work of the Amber
developers, so you build `references/` once from your own copy of the PDF, with one command. This
project is not affiliated with or endorsed by the Amber developers.

## What you need

- Python 3.9 or later with PyMuPDF and PyYAML: `python3 -m pip install pymupdf pyyaml`
- `pdftotext` from Poppler: `brew install poppler` (macOS), `sudo apt install poppler-utils`
  (Debian, Ubuntu) or `conda install -c conda-forge poppler`
- The Amber 2026 Reference Manual, `Amber26.pdf`, from the [Amber manuals page](https://ambermd.org/Manuals.php)

Once the references are built, the skill's own scripts need only Python 3.

## Install

**Claude Code.** Clone into a folder named `amber-md` (a skill's folder name must match its name), then
build the references:

```
git clone https://github.com/pablo-arantes/amber26-skill.git ~/.claude/skills/amber-md
cd ~/.claude/skills/amber-md
python3 tools/build_references.py /path/to/Amber26.pdf
```

For one project only, clone into `<project>/.claude/skills/amber-md` instead.

**Claude apps (claude.ai, desktop).** Clone anywhere, build the references as above, then package the
skill and upload `dist/amber-md.skill` in the app's skill settings:

```
python3 tools/package_skill.py
```

## Building the references

`tools/build_references.py` converts PDF pages 15-1102 into `references/`: 64 Markdown files (one per
chapter, large chapters split, with `<!-- page N -->` markers), `flags.json`, `INDEX.md`,
`keywords.md`, `toc.json` and `manual_index.tsv`. Then it runs `scripts/check_coverage.py`. It takes a
few minutes.

The skill was made from one revision of Amber26.pdf (1,115 pages; SHA-256 in `tools/manual.sha256`).
With that file the script compares every output with `tools/references.sha256`, made with the
versions listed at its top. Another revision still builds, but the hand fixes in
`tools/manual_fixes.yaml` and the pages cited in `SKILL.md` and `templates/` may not match it, and the
script warns.

`references/` is in `.gitignore`. The built files, and any `.skill` package made from them, hold the
manual's text, so keep them for your own use.

## Layout

| Path | Contents |
|---|---|
| `SKILL.md` | the instructions Claude follows |
| `references/` | built from your PDF; not in the repository |
| `scripts/` | `lookup.py` (flag lookup), `check_input.py` (input checker), `check_coverage.py` (consistency checks) |
| `templates/` | ready-to-edit inputs, every line cited; `templates/README.md` lists them |
| `docs/` | the conversion report: what the conversion could not reproduce exactly |
| `tools/` | building and packaging: PDF conversion, splitting, flag and index builders, checker tests |
| `evals/` | test cases for the skill, in the `claude plugin eval` layout |
| `testing/` | results of the test runs: prompts, outputs, grades and a review page (`TESTING.md` explains them) |

Checker tests: `python3 tools/tests/run_check_input_tests.py` (after building the references).

## Sources and status

Flags, defaults and rules come from the Amber26 Reference Manual and are cited by section and PDF
page. A few facts come from the AmberTools 26.0 data files instead (for example the force-field load
order in `templates/tleap/nucleic_acid.leap`), and are labelled as such. The templates were written
against the manual and those data files, then run with AmberTools 26 on macOS on small test systems
(December 2026: tleap, ParmEd, antechamber, prepgen, parmchk2, sander, MMPBSA.py, cpptraj), and what
failed was fixed. Not run yet: the GaMD and TI inputs and anything else under pmemd (sander stood in
for the MD inputs), and the RESP step of the covalent-residue example (AM1-BCC charges stood in).
Check the output of each step. How the skill was tested, and the results: [TESTING.md](TESTING.md).

If you publish results, cite Amber as the manual asks.

## License

The code, templates and documentation in this repository are under the MIT License (`LICENSE`). The
Amber26 Reference Manual, and the `references/` you build from it, are not covered by it.
