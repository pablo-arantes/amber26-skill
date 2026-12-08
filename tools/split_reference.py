#!/usr/bin/env python3
"""Split the converted manual stream (convert_manual.py output) into references/*.md per split.yaml.

Usage: split_reference.py FULL.md split.yaml OUT_DIR
"""
import re
import sys
from pathlib import Path

import yaml

SRC = "Amber 2026 Reference Manual (Amber26 / AmberTools26), Amber26.pdf"


def scan(lines):
    """Return heading positions outside code fences: list of (idx, level, text)."""
    out, fence = [], False
    for i, l in enumerate(lines):
        if l.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        m = re.match(r"^(#{1,4}) (.+)$", l)
        if m:
            out.append((i, len(m.group(1)), m.group(2).strip()))
    return out


def page_at(lines, idx):
    for j in range(idx, -1, -1):
        m = re.match(r"<!-- page (\d+) -->", lines[j])
        if m:
            return int(m.group(1))
    return None


def pages_in(lines, a, b):
    first = page_at(lines, a)
    last = first
    for l in lines[a:b]:
        m = re.match(r"<!-- page (\d+) -->", l)
        if m:
            last = int(m.group(1))
    return first, last


def secnum(text):
    m = re.match(r"^(\d+(?:\.\d+)*)\.?\s", text)
    return m.group(1) if m else None


def key(n):
    return tuple(int(x) for x in str(n).split("."))


def main():
    full, cfg, outdir = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    outdir.mkdir(parents=True, exist_ok=True)
    lines = open(full).read().split("\n")
    conf = yaml.safe_load(open(cfg))["chapters"]
    heads = scan(lines)
    fixes = {}
    fx_path = Path(cfg).with_name("manual_fixes.yaml")
    if fx_path.exists():
        for fx in yaml.safe_load(open(fx_path)) or []:
            fixes.setdefault(fx["file"], []).append(fx)
    chap = [(i, t) for i, lv, t in heads if lv == 1 and (re.match(r"^\d+\. ", t) or t == "Bibliography")]
    written = []

    def adj(start):  # pull a preceding page marker into the chapter
        if start > 0 and lines[start - 1].startswith("<!-- page"):
            return start - 1
        if start > 1 and lines[start - 2].startswith("<!-- page") and not lines[start - 1].strip():
            return start - 2
        return start

    chap = [(adj(i), t) for i, t in chap]
    for ci, (start, title) in enumerate(chap):
        end = chap[ci + 1][0] if ci + 1 < len(chap) else len(lines)
        cnum = "bibliography" if title == "Bibliography" else int(title.split(".")[0])
        entries = conf[cnum]
        secs = [(i, t) for i, lv, t in heads if lv == 2 and start <= i < end]
        for e in entries:
            if "sections" not in e:
                chunks = [(start, end)]
                labels = ["all sections"]
                files = [e["file"]]
            else:
                a, b = e["sections"]
                sel = [(i, t) for i, t in secs if key(a) <= key(secnum(t)) <= key(b)]
                s0 = sel[0][0]
                after = [i for i, t in secs if key(secnum(t)) > key(b)]
                s1 = after[0] if after else end
                if key(secnum(secs[0][1])) == key(a):
                    s0 = start  # first file also takes chapter title/preamble
                files = e.get("files", [e.get("file")])
                if len(files) == 1:
                    chunks = [(s0, s1)]
                elif e.get("cuts"):  # fixed cut points: the sections where the 2nd, 3rd, ... file start
                    pos = {secnum(t): i for i, lv, t in heads if lv == 3 and s0 < i < s1}
                    missing = [c for c in e["cuts"] if c not in pos]
                    if missing or len(e["cuts"]) != len(files) - 1:
                        sys.exit(f"split.yaml: bad cuts {e['cuts']} for {files} (not level-3 headings: {missing})")
                    bounds = [s0] + [pos[c] for c in e["cuts"]] + [s1]
                    chunks = list(zip(bounds[:-1], bounds[1:]))
                else:
                    subs = [i for i, lv, t in heads if lv == 3 and s0 < i < s1]
                    total = sum(len(l) for l in lines[s0:s1])
                    cuts, acc, target = [], 0, total / len(files)
                    pos = s0
                    for si in subs:
                        acc = sum(len(l) for l in lines[s0:si])
                        if acc >= target * (len(cuts) + 1) and len(cuts) < len(files) - 1:
                            cuts.append(si)
                    bounds = [s0] + cuts + [s1]
                    chunks = list(zip(bounds[:-1], bounds[1:]))
                labels = []
                for c0, c1 in chunks:
                    hs = [t for i, lv, t in heads if c0 <= i < c1 and lv in (2, 3)]
                    nums = [secnum(t) for t in hs if secnum(t)]
                    labels.append(f"{nums[0]} to {nums[-1]}" if nums else "")
            for f, (c0, c1), lab in zip(files, chunks, labels):
                p0, p1 = pages_in(lines, c0, c1)
                body = lines[c0:c1]
                ctitle = title if cnum == "bibliography" else title
                hdr = [f"<!-- amber-md reference file. Source: {SRC}. Chapter: {ctitle}. "
                       f"Sections: {lab}. PDF pages {p0}-{p1}. Auto-converted by tools/convert_manual.py; "
                       f"equations and some tables need checking against the PDF (see docs/conversion-report.md). -->", ""]
                if not any(l.startswith("# ") for l in body[:6]):
                    hdr += [f"# {ctitle} (continued: sections {lab})", ""]
                if not (body and body[0].startswith("<!-- page")):
                    hdr += [f"<!-- page {p0} -->"]
                txt = "\n".join(hdr + body).rstrip() + "\n"
                txt = re.sub(r"\n{3,}", "\n\n", txt)
                for fx in fixes.get(f, []):
                    if fx["find"] not in txt:
                        print(f"WARNING fix not applied in {f}: {fx['find']!r}", file=sys.stderr)
                    txt = txt.replace(fx["find"], fx["replace"])
                # the PDF builds "not equal" from a combining slash (U+0338) over "="
                txt = re.sub(r"[ \t]*\u0338[ \t]*=[ \t]*", " \u2260 ", txt)
                (outdir / f).write_text(txt)
                written.append((f, p0, p1, len(txt)))
    for w in written:
        print(*w, sep="\t")


if __name__ == "__main__":
    main()
