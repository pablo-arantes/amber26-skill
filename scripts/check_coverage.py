#!/usr/bin/env python3
"""Check that the amber-md references cover the Amber26 manual, and that the lookup files are current.

Runs on the skill folder alone (no PDF needed): references/*.md, flags.json, toc.json (the PDF outline),
manual_index.tsv (the printed index), INDEX.md and keywords.md.

Checks
  1. files      every reference file has its header and an unbroken run of PDF page markers
  2. toc        every chapter and section of the PDF outline has its heading (same number, matching
                title, page within 1)
  3. index_md   INDEX.md lists every numbered heading at its current line (else re-run build_index.py)
  4. keywords   every section line in keywords.md points at that heading's current line
  5. flags      flags.json: valid, one entry per line, unique ids, required fields, file/section/page
                exist, see_also targets exist
  6. printed    every printed-index term is located in the text, and every variable-like term is in
                flags.json, apart from the listed exceptions (each with its reason)
  7. samples    every variable set in the manual's sample namelists is in flags.json

Usage: check_coverage.py [SKILL_DIR] [-v]
Exit status 1 if any check fails.
"""
import argparse
import difflib
import json
import re
import sys
from pathlib import Path

HEAD_RE = re.compile(r"^(#{1,4}) (\d+(?:\.\d+)*)\.? (.*)$")
PAGE_RE = re.compile(r"^<!-- page (\d+) -->")
FILE_INFO_RE = re.compile(r"Chapter: (.*?)\. Sections: (.*?)\. PDF pages (\d+)-(\d+)\.")
KINDS = {"namelist_variable", "keyword", "command", "cli_option", "file", "api_field"}

# Variable-like terms of the printed index that are not flags.json entries, with the reason.
INDEX_TERM_EXCEPTIONS = {
    "acdoctor": "program (16.4.1)", "am1bcc": "program (16.3.2)", "antechamber": "program (16.1.1)",
    "atomtype": "program (16.3.1)", "bondtype": "program (16.3.3)", "espgen": "program (16.3.5)",
    "match": "program (16.4.4)", "match_atomname": "program (16.4.5)", "parmcal": "program (16.4.2)",
    "parmchk2": "program (16.1.2)", "prepgen": "program (16.3.4)", "residuegen": "program (16.4.3)",
    "respgen": "program (16.3.6)", "rism1d": "program (8.4)", "sander": "program (ch. 23)",
    "paramfit": "program (ch. 17)", "multisander": "program (23.12)", "multipmemd": "program (23.12)",
    "packmol-memgen": "program (13.8)", "packmol-memgen-gui": "program (13.8.3)",
    "packmol-memgen-web": "program (13.8.3)", "cphstats": "program (28.7)", "cestats": "program (29.6)",
    "nfe_abmd": "NFE module name (27.5)", "nfe_bbmd": "NFE module name (27.5)", "nfe_pmd": "NFE module name (27.5)",
    "nfe_smd": "NFE module name (27.5)", "nfe_stsm": "NFE module name (27.5)",
    "alpha": "general term", "gpu": "general term", "solvation": "general term", "thermodynamics": "general term",
    "lambda-scheduling": "feature name (27.1.6); its command-line file option is -lambda_sch",
    "sirahff": "force-field folder name (3.12)", "nvec": "part of the name mdiis_nvec",
    "add_12_6_4": "index spelling of the ParmEd action add12_6_4", "add_pdb": "index spelling of the ParmEd action addPDB",
    "anchor_postion": "index typo for anchor_position", "parameterfle": "index typo for parameter_file",
    "dtfb_disper": "index typo for dftb_disper", "nkout": "index spelling; the text has kout (8.4.1)",
    "nrout": "index spelling; the text has rout (8.4.1)",
    "link_atomic_no": "not in the text (stale index entry)", "neb_free_test": "not in the text (stale index entry)",
    "nfft_for_gridtype": "not in the text (stale index entry)", "parmresinfo": "not in the text (stale index entry)",
    "termi": "not in the text (stale index entry)",
}
# Printed-index entries that cannot be found on or next to their printed page.
PAGE_ONLY_OK = {"add_12_6_4", "anchor_postion", "CEMD", "CpHMD", "dtfb_disper", "link_atomic_no", "neb_free_test",
                "nfe_abmd", "nfe_bbmd", "nfe_pmd", "nfe_smd", "nfe_stsm", "nfft_for_gridtype", "nkout", "nrout",
                "parameterfle", "parmresinfo", "termi", "transform", "Universal Correction"}
SAMPLE_SKIP_NAMELISTS = {"&name"}  # generic syntax example in 23.4 (var1, var2, ...)


CODE_CONT = "<!-- code block continues -->"
JOIN = "\x00join"


def join_split_fences(lines):
    """A code block that crosses a PDF page break is split there: closing fence, page marker,
    CODE_CONT, reopening fence. Return the lines with the fences, the blank line and CODE_CONT
    replaced by JOIN (page markers kept), so that the block reads as one; also return the CODE_CONT
    lines that do not have that shape."""
    out, bad = list(lines), []
    for i, ln in enumerate(lines):
        if ln.strip() != CODE_CONT:
            continue
        k = i - 1
        while k >= 0 and (not lines[k].strip() or PAGE_RE.fullmatch(lines[k].strip())):
            k -= 1
        j = i + 1
        if k >= 0 and j < len(lines) and lines[k].strip() == "```" and lines[j].strip() == "```" \
                and PAGE_RE.fullmatch(lines[i - 1].strip()):
            for x in range(k, j + 1):
                if not PAGE_RE.fullmatch(lines[x].strip()):
                    out[x] = JOIN
        else:
            bad.append(i + 1)
    return out, bad


def clean(s):
    s = re.sub(r"\*\*|`|\\", "", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)([^*]+?)\*(?![A-Za-z_*])", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def scan(path):
    lines = path.read_text().split("\n")
    heads, pages, fence, page = [], [], False, None
    for i, ln in enumerate(lines, 1):
        m = PAGE_RE.match(ln)
        if m:
            page = int(m.group(1))
            pages.append(page)
            continue
        if ln.startswith("```"):
            fence = not fence
            continue
        if not fence:
            h = HEAD_RE.match(ln)
            if h:
                heads.append({"level": len(h.group(1)), "number": h.group(2), "title": clean(h.group(3)),
                              "line": i, "page": page})
    info = FILE_INFO_RE.search(lines[0]) if lines else None
    p0, p1 = (int(info.group(3)), int(info.group(4))) if info else (None, None)
    for h in heads:
        if h["page"] is None:
            h["page"] = p0
    return {"name": path.name, "lines": lines, "heads": heads, "pages": pages, "info": info, "p0": p0, "p1": p1}


class Report:
    def __init__(self, verbose):
        self.verbose, self.failed = verbose, []

    def result(self, name, problems, summary):
        status = "FAIL" if problems else "ok  "
        print(f"[{status}] {name}: {summary}")
        if problems:
            self.failed.append(name)
            for p in problems[: (None if self.verbose else 25)]:
                print("        -", p)
            if len(problems) > 25 and not self.verbose:
                print(f"        ... {len(problems) - 25} more (use -v)")


def norm_title(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("skill_dir", nargs="?", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    ref = Path(a.skill_dir) / "references"
    if not (ref / "flags.json").is_file():
        sys.exit("references/flags.json not found: build the references first with python3 tools/build_references.py /path/to/Amber26.pdf (see README.md).")
    rep = Report(a.verbose)
    refs = [scan(p) for p in sorted(ref.glob("[0-9]*.md"))]
    byname = {r["name"]: r for r in refs}
    secmap = {}
    for r in refs:
        for h in r["heads"]:
            secmap.setdefault(h["number"], (r, h))

    # 1. files
    probs, nsplit = [], 0
    for r in refs:
        if not r["info"]:
            probs.append(f"{r['name']}: missing header comment")
            continue
        want = list(range(r["p0"], r["p1"] + 1))
        if sorted(set(r["pages"])) != want:
            miss = sorted(set(want) - set(r["pages"]))
            probs.append(f"{r['name']}: page markers {r['p0']}-{r['p1']} incomplete (missing {miss[:8]})")
        if r["pages"] != sorted(r["pages"]):
            probs.append(f"{r['name']}: page markers out of order")
        r["joined"], bad = join_split_fences(r["lines"])
        nsplit += r["lines"].count(CODE_CONT)
        probs += [f"{r['name']} L{i}: '{CODE_CONT}' without the fence / page marker / fence around it" for i in bad]
    rep.result("files", probs, f"{len(refs)} reference files, {nsplit} code blocks split at a page break")

    # 2. toc
    probs, nchap, nsec = [], 0, 0
    toc = json.load(open(ref / "toc.json"))["entries"]
    for e in toc:
        if e["level"] == 2 and e["number"]:
            nchap += 1
            if not any(r["info"] and r["info"].group(1).startswith(e["number"] + ".") for r in refs):
                probs.append(f"chapter {e['number']} {e['title']}: no reference file")
        elif e["level"] == 3:
            nsec += 1
            hit = secmap.get(e["number"])
            if not hit:
                probs.append(f"section {e['number']} {e['title']} (p.{e['page']}): no heading")
                continue
            r, h = hit
            ratio = difflib.SequenceMatcher(None, norm_title(e["title"]), norm_title(h["title"])).ratio()
            if ratio < 0.85:
                probs.append(f"section {e['number']}: outline '{e['title']}' vs heading '{h['title']}' ({r['name']} L{h['line']})")
            if h["page"] is None or abs(h["page"] - e["page"]) > 1:
                probs.append(f"section {e['number']}: outline page {e['page']} vs heading page {h['page']}")
    rep.result("toc", probs, f"{nchap} chapters and {nsec} sections of the PDF outline")

    # 3. INDEX.md
    probs, n = [], 0
    idx = (ref / "INDEX.md").read_text()
    for r in refs:
        for h in r["heads"]:
            if h["level"] < 2:
                continue
            n += 1
            line = f"- {h['number']} {h['title']} — L{h['line']}, p.{h['page']}"
            if line not in idx:
                probs.append(f"{r['name']}: '{h['number']} {h['title']}' at L{h['line']} not in INDEX.md (re-run tools/build_index.py)")
    rep.result("index_md", probs, f"{n} headings")

    # 4. keywords.md
    probs, n = [], 0
    for ln in (ref / "keywords.md").read_text().split("\n"):
        m = re.match(r"^\s+- (\d+(?:\.\d+)*) (.*) — (\S+\.md) L(\d+), p\.(\d+)$", ln)
        if not m:
            continue
        n += 1
        r = byname.get(m.group(3))
        ok = r and any(h["number"] == m.group(1) and h["line"] == int(m.group(4)) for h in r["heads"])
        if not ok:
            probs.append(f"keywords.md: {m.group(1)} -> {m.group(3)} L{m.group(4)} is stale (re-run tools/build_index.py)")
    rep.result("keywords", probs, f"{n} section links")

    # 5. flags.json
    probs = []
    raw = (ref / "flags.json").read_text()
    try:
        flags = json.loads(raw)
    except ValueError as exc:
        rep.result("flags", [f"flags.json is not valid JSON: {exc}"], "")
        flags = {"entries": []}
    E = flags["entries"]
    body = raw.split("\n")[2:-2]
    for k, ln in enumerate(body):
        try:
            json.loads(ln.rstrip().rstrip(","))
        except ValueError:
            probs.append(f"flags.json line {k + 3} is not one whole entry")
            break
    ids = {}
    for e in E:
        if e.get("id") in ids:
            probs.append(f"duplicate id {e.get('id')}")
        ids[e.get("id")] = e
    for e in E:
        eid = e.get("id")
        for f in ("id", "key", "name", "program", "kind", "file", "section", "page"):
            if e.get(f) in (None, ""):
                probs.append(f"{eid}: missing {f}")
        if e.get("kind") not in KINDS:
            probs.append(f"{eid}: unknown kind {e.get('kind')}")
        if not (e.get("description") or e.get("values") or e.get("syntax")):
            probs.append(f"{eid}: no description, values or syntax")
        r = byname.get(e.get("file"))
        if not r:
            probs.append(f"{eid}: file {e.get('file')} not found")
            continue
        if not any(h["number"] == e.get("section") for h in r["heads"]):
            probs.append(f"{eid}: section {e.get('section')} not a heading of {r['name']}")
        if r["p0"] and not (r["p0"] <= (e.get("page") or 0) <= r["p1"]):
            probs.append(f"{eid}: page {e.get('page')} outside {r['name']} ({r['p0']}-{r['p1']})")
        for s in e.get("see_also") or []:
            if s not in ids:
                probs.append(f"{eid}: see_also {s} does not exist")
    rep.result("flags", probs, f"{len(E)} entries, {len({e['program'] for e in E})} programs")

    # 6. printed index
    probs = []
    rows = []
    for ln in (ref / "manual_index.tsv").read_text().split("\n"):
        if not ln or ln.startswith("#") or ln.startswith("term\t"):
            continue
        rows.append(ln.split("\t"))
    located = sum(1 for x in rows if x[5] in ("exact", "nocase", "nearby"))
    for x in rows:
        if x[5] not in ("exact", "nocase", "nearby") and x[0] not in PAGE_ONLY_OK:
            probs.append(f"printed index '{x[0]}' (p.{x[1]}) not found on or next to its page")
        if x[2] and (x[2] not in byname or int(x[3]) > len(byname[x[2]]["lines"])):
            probs.append(f"printed index '{x[0]}': bad location {x[2]} L{x[3]}")
    names = set()
    for e in E:
        cands = [e["name"]] + (e.get("aliases") or []) + ([e["printed_as"]] if e.get("printed_as") else [])
        cands += [str(v["value"]) for v in e.get("values") or []]
        for c in cands:
            names.add(c.lower())
            names.add(c.lower().lstrip("-"))
    terms = sorted({x[0] for x in rows})
    var_terms = [t for t in terms if re.fullmatch(r"[A-Za-z][A-Za-z0-9_\-]*(\([0-9a-z,]*\))?", t)
                 and ("_" in t or t.islower())]
    missing = []
    for t in var_terms:
        k = re.sub(r"\(.*\)", "", t).lower().rstrip("_")
        if k not in names and t not in INDEX_TERM_EXCEPTIONS:
            missing.append(t)
    probs += [f"variable-like index term '{t}' not in flags.json" for t in missing]
    rep.result("printed", probs, f"{len(terms)} terms, {located}/{len(rows)} page references located in the text; "
                                 f"{len(var_terms) - len(missing)}/{len(var_terms)} variable-like terms in flags.json "
                                 f"({len([t for t in var_terms if t in INDEX_TERM_EXCEPTIONS])} listed exceptions)")

    # 7. sample namelists
    probs, n = [], 0
    known = {x for x in names}
    seen = set()
    for r in refs:
        fence, cur = False, None
        for i, ln in enumerate(r.get("joined") or r["lines"], 1):
            if ln == JOIN or PAGE_RE.fullmatch(ln.strip()):
                continue
            if ln.strip().startswith("```"):
                fence, cur = not fence, None
                continue
            if not fence:
                continue
            body_ln = ln
            m = re.match(r"^\s*&([A-Za-z_]\w*)", body_ln)
            if m and m.group(1).lower() != "end":
                cur = "&" + m.group(1).lower()
                body_ln = body_ln[m.end():]
            if cur is None:
                continue
            code = body_ln.split("!")[0]
            for v in re.findall(r"([A-Za-z_]\w*)\s*(?:\([\d,:\s]*\))?\s*=", code):
                if cur in SAMPLE_SKIP_NAMELISTS:
                    continue
                n += 1
                if v.lower() not in known and (cur, v.lower()) not in seen:
                    seen.add((cur, v.lower()))
                    probs.append(f"{r['name']} L{i}: {cur} {v} not in flags.json")
            if re.search(r"(^|\s|,)(/|&end)\s*$", code, re.I):
                cur = None
    rep.result("samples", probs, f"{n} assignments in sample namelists")

    print()
    print("FAILED: " + ", ".join(rep.failed) if rep.failed else "All checks passed.")
    sys.exit(1 if rep.failed else 0)


if __name__ == "__main__":
    main()
