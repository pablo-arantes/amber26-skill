#!/usr/bin/env python3
"""Parse the printed Index of the Amber26 manual (PDF pp. 1103-1115) into JSON: [{term, pages}].

Usage: parse_index.py Amber26.pdf out.json [first_page last_page]
Also imported by tools/build_index.py (function parse). Needs pdftotext (poppler-utils).
"""
import json
import re
import subprocess
import sys


def parse(pdf, first=1103, last=1115):
    txt = subprocess.run(["pdftotext", "-f", str(first), "-l", str(last), "-raw", pdf, "-"],
                         capture_output=True, text=True, check=True).stdout
    entries, buf = [], ""
    for line in txt.splitlines():
        line = line.strip()
        if not line or line in ("Index", "INDEX", "Symbols", "Numbers") or re.fullmatch(r"[A-Z]", line) or line.isdigit():
            continue
        line = buf + " " + line if buf else line
        m = re.match(r"^(.*?),\s*([\dfi, –-]+)$", line)
        if m:
            term = m.group(1).replace("\\_", "_").strip()
            pages = [p.strip() for p in m.group(2).split(",") if p.strip()]
            entries.append({"term": term, "pages": pages})
            buf = ""
        else:
            buf = line  # wrapped entry
    return entries


if __name__ == "__main__":
    pdf, out = sys.argv[1], sys.argv[2]
    first, last = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (1103, 1115)
    entries = parse(pdf, first, last)
    json.dump(entries, open(out, "w"), indent=0)
    print(len(entries), "index entries")
