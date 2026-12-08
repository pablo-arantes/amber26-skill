#!/usr/bin/env python3
"""Build references/ for the amber-md skill from your own copy of the Amber26 Reference Manual.

Usage:
  python3 tools/build_references.py /path/to/Amber26.pdf [--work DIR] [--report]

This repository does not contain the manual's text. The script converts PDF pages 15-1102 to
Markdown, splits it into references/NN_*.md, builds references/flags.json, INDEX.md, keywords.md,
toc.json and manual_index.tsv, and runs scripts/check_coverage.py. It needs Python 3.9 or later,
PyMuPDF, PyYAML and pdftotext (Poppler), and takes a few minutes.

The skill was made from one revision of Amber26.pdf, whose SHA-256 is in tools/manual.sha256. With
that file every output is compared with tools/references.sha256. Another revision still builds, but
the hand fixes in tools/manual_fixes.yaml and the pages cited in SKILL.md and templates/ may not
match it, so check the results.

Intermediate files (the whole converted text and the logs) go to a new temporary folder, or to
--work DIR, and the script prints where; delete them when you no longer need them. Existing files
in references/ are overwritten; files that this build does not produce are left alone and listed.
--report also rewrites docs/conversion-report.md (slower).

The built references/ hold the manual's text. Keep them, and any .skill package made from them, for
your own use.
"""
import argparse
import hashlib
import importlib.util
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
SKILL = TOOLS.parent
FIRST, LAST = 15, 1102  # content pages of Amber26.pdf; front matter and the printed index are not converted


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_requirements():
    missing = []
    if sys.version_info < (3, 9):
        missing.append("Python 3.9 or later")
    for module, package in (("pymupdf", "pymupdf"), ("yaml", "pyyaml")):
        if importlib.util.find_spec(module) is None:
            missing.append(f"the Python package {package} (python3 -m pip install {package})")
    if shutil.which("pdftotext") is None:
        missing.append("pdftotext from Poppler (macOS: brew install poppler; Debian/Ubuntu: "
                       "sudo apt install poppler-utils; conda: conda install -c conda-forge poppler)")
    if missing:
        sys.exit("Missing: " + "; ".join(missing) + ".")


def read_manifest(path):
    """Return {relative path: sha256} from a sha256sum-style file ('#' lines are comments)."""
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                digest, name = line.split(None, 1)
                out[name.strip()] = digest
    return out


def step(label, args, work, log, stdout=None):
    print(f"  {label} ...", flush=True)
    with open(work / log, "w", encoding="utf-8") as err:
        out = open(work / stdout, "w", encoding="utf-8") if stdout else err
        try:
            result = subprocess.run([sys.executable, "-I", *map(str, args)], cwd=work,
                                    stdout=out, stderr=err)
        finally:
            if stdout:
                out.close()
    if result.returncode != 0:
        sys.exit(f"{label} failed (exit status {result.returncode}). See {work / log}.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", help="your copy of Amber26.pdf")
    ap.add_argument("--work", help="folder for intermediate files (default: a new temporary folder)")
    ap.add_argument("--report", action="store_true", help="also rewrite docs/conversion-report.md")
    a = ap.parse_args()

    pdf = Path(a.pdf).expanduser().resolve()
    if not pdf.is_file():
        sys.exit(f"Not a file: {pdf}")
    check_requirements()

    expected_pdf = (TOOLS / "manual.sha256").read_text(encoding="utf-8").split()[0]
    pdf_matches = sha256(pdf) == expected_pdf
    if pdf_matches:
        print(f"{pdf.name}: the revision this skill was made from.")
    else:
        print(f"WARNING: {pdf.name} is not the revision this skill was made from (SHA-256 in "
              "tools/manual.sha256). The build will run, but check its results: the hand fixes and "
              "the cited pages may not match this file.")

    if a.work:
        work = Path(a.work).expanduser().resolve()
        work.mkdir(parents=True, exist_ok=True)
        if (work / "references").exists() and any((work / "references").iterdir()):
            sys.exit(f"{work / 'references'} is not empty; give an empty or new --work folder.")
    else:
        work = Path(tempfile.mkdtemp(prefix="amber-md-build-"))
    refs = work / "references"
    refs.mkdir(exist_ok=True)
    print(f"Intermediate files: {work}")

    step("Converting the PDF to Markdown", [TOOLS / "convert_manual.py", pdf, "full.md", FIRST, LAST],
         work, "convert.log")
    step("Splitting into reference files", [TOOLS / "split_reference.py", "full.md", TOOLS / "split.yaml",
         "references"], work, "split.log", stdout="split.tsv")
    step("Building flags.json", [TOOLS / "build_flags.py", "references", TOOLS / "flag_context.yaml",
         "references/flags.json"], work, "flags.log")
    step("Building INDEX.md, keywords.md, toc.json and manual_index.tsv",
         [TOOLS / "build_index.py", "references", TOOLS / "keywords.yaml", "--pdf", pdf], work, "index.log")

    built = sorted(p.name for p in refs.iterdir() if p.is_file())
    expected = read_manifest(TOOLS / "references.sha256")
    if pdf_matches and expected:
        got = {f"references/{n}": sha256(refs / n) for n in built}
        differ = sorted(n for n in expected if n in got and got[n] != expected[n])
        missing = sorted(n for n in expected if n not in got)
        extra = sorted(n for n in got if n not in expected)
        if differ or missing or extra:
            print("WARNING: the output differs from the reference build in tools/references.sha256:")
            for label, names in (("differs", differ), ("missing", missing), ("not expected", extra)):
                for n in names:
                    print(f"    {label}: {n}")
            print("  A different PyMuPDF or Poppler version can cause this (the reference build's "
                  "versions are in the header of tools/references.sha256). The skill may still work: "
                  "read the coverage check below.")
        else:
            print(f"  All {len(got)} files match tools/references.sha256.")

    dest = SKILL / "references"
    dest.mkdir(exist_ok=True)
    for n in built:
        shutil.copyfile(refs / n, dest / n)
    left = sorted(p.name for p in dest.iterdir() if p.is_file() and p.name not in built)
    print(f"Wrote {len(built)} files to {dest}.")
    if left:
        print("  Not produced by this build (left in place): " + ", ".join(left))

    print("Coverage and consistency checks (scripts/check_coverage.py):", flush=True)
    cov = subprocess.run([sys.executable, "-I", str(SKILL / "scripts" / "check_coverage.py"), str(SKILL)])

    if a.report:
        step("Writing docs/conversion-report.md",
             [TOOLS / "conversion_report.py", pdf, "full.md", "references", "split.tsv",
              "references/manual_index.tsv", SKILL / "docs" / "conversion-report.md"], work, "report.log")

    print(f"Done. Intermediate files are in {work} and can be deleted.")
    print("The files in references/ contain the manual's text: keep them for your own use.")
    return cov.returncode


if __name__ == "__main__":
    sys.exit(main())
