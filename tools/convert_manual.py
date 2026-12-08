#!/usr/bin/env python3
"""Convert the Amber Reference Manual PDF into one Markdown stream.

Stage 2 of the amber-md build. Layout-aware conversion with PyMuPDF:
  - headings from NimbusSanL-Bold sizes (20.7 -> #, 14.3 -> ##, 12 -> ###, numbered 10pt -> ####)
  - description lists (flag name in NimbusSanL-Bold 10 + description) -> nested "- **flag**: ..." items
  - monospace rows -> fenced code blocks, column spacing rebuilt from glyph positions
  - ruled tables (PyMuPDF find_tables) and unruled column tables -> Markdown tables
  - display equations (Computer Modern / Symbol fonts) -> flagged blockquotes for review
  - figure text (Helvetica, Calibri, ... and raster images) dropped, with a placeholder
  - <!-- page N --> markers so every file keeps PDF page references; a code block that crosses a
    page break is split there: closing fence, page marker, <!-- code block continues -->, new fence

Usage: convert_manual.py MANUAL.pdf OUT.md [first_page last_page] [--report report.json]
Pages are 1-based PDF page numbers.
"""
import json
import re
import sys
from collections import Counter, defaultdict

import pymupdf

BODY_PREFIXES = ("Nimbus", "CM", "StandardSym", "LCIRCLE", "MSAM", "MSBM", "grmn", "rsfs", "SFTT")
MATH_PREFIXES = ("CMR", "CMMI", "CMSY", "CMEX", "StandardSym", "MSAM", "MSBM", "grmn", "rsfs")
MONO_PREFIXES = ("NimbusMonL", "CMTT", "SFTT")
HEADER_Y = 60      # running header baseline is ~y=47..57
FOOTER_Y = 730     # page number at y~740
NUM_HEAD_RE = re.compile(r"^\d+(\.\d+){3,}\.?\s")
ENUM_RE = re.compile(r"^(\(?\d{1,2}[.)]|\([a-z]\)|[a-z]\))\s")
BULLETS = ("•", "\x07", "◦", "–")
BIB_RE = re.compile(r"^\[\d+\]\s")
BIB_FIRST_PAGE = 1038  # bibliography entries "[n] ..." start new paragraphs only there
SOFT = "\u00ad"  # marks an end-of-line hyphen until we know if it was a real hyphen


CODE_CONT = "<!-- code block continues -->"  # follows the page marker where a code block crosses a page


def resolve_hyphens(md):
    """Decide each end-of-line hyphen from document-wide usage: keep it when the hyphenated
    form occurs elsewhere and the joined form does not (e.g. nfe-umbrella-slice)."""
    words = Counter(re.findall(r"[A-Za-z][A-Za-z0-9_-]*", md.replace(SOFT, " ")))

    def fix(m):
        a, b = m.group(1), m.group(2)
        a_last = re.split(r"[^A-Za-z0-9_]", a)[-1]
        b_first = re.split(r"[^A-Za-z0-9_]", b)[0]
        joined, hyph = a_last + b_first, a_last + "-" + b_first
        if "-" in a or "-" in b or a_last.lower() == "www":
            # TeX breaks a word with an explicit hyphen only at its hyphens (tinker-to-amber);
            # www-personal.umich.edu is a host name
            return a + "-" + b
        if words.get(hyph, 0) > words.get(joined, 0):
            return a + "-" + b
        if words.get(joined, 0) == 0 and words.get(a_last, 0) >= 2 and words.get(b_first, 0) >= 2 \
                and len(a_last) >= 4 and len(b_first) >= 4:
            return a + "-" + b  # both halves are words in their own right (e.g. hypernetted-chain)
        return a + b

    return re.sub(r"([A-Za-z0-9_-]+)" + SOFT + r"([A-Za-z0-9_-]+)", fix, md).replace(SOFT, "-")


def wordy(row):
    """A row that reads as running text (a word of 3+ letters, or a closing ")" / "]"), not a piece of a
    display equation such as "√", "1", "N−1" or an equation number "(11.30)"."""
    t = "".join(sp["text"] for sp in row.spans).strip()
    if re.fullmatch(r"\(\d+(\.\d+)*\)", t):
        return False
    return bool(re.search(r"[A-Za-z]{3,}", t)) or t.endswith((")", "]"))


def is_body(font):
    return font.startswith(BODY_PREFIXES)


def is_math(font):
    return font.startswith(MATH_PREFIXES)


def is_mono(font):
    return font.startswith(MONO_PREFIXES)


def style_of(span):
    f = span["font"]
    if is_mono(f):
        return "code"
    if is_math(f):
        return "plain"
    if "SanL-Bold" in f or "Medi" in f or f.endswith("-Bold"):
        return "bold"
    if "Ital" in f or "Obli" in f:
        return "ital"
    return "plain"


class Seg:
    """A PyMuPDF line: spans with chars."""

    def __init__(self, line):
        self.spans = []
        for sp in line["spans"]:
            text = "".join(c["c"] for c in sp["chars"])
            if not text:
                continue
            if sp["font"].startswith("LCIRCLE"):
                continue  # LaTeX lcircle font: rounded-frame corners only, never text (ch. 3 p.33 prints them as ' $ & %)
            self.spans.append({
                "font": sp["font"], "size": round(sp["size"], 1), "text": text,
                "bbox": sp["bbox"], "chars": sp["chars"], "origin": sp["origin"],
            })
        self.bbox = line["bbox"]

    @property
    def x0(self):
        return self.bbox[0]

    @property
    def x1(self):
        return self.bbox[2]

    def baseline(self):
        # baseline of the largest span (avoids sub/superscripts)
        big = max(self.spans, key=lambda s: (s["size"], len(s["text"].strip())))
        return big["origin"][1]

    def text(self):
        return "".join(s["text"] for s in self.spans)


class Row:
    def __init__(self, segs, page):
        self.segs = sorted(segs, key=lambda s: s.x0)
        self.page = page
        self.y = min(s.baseline() for s in self.segs)
        self.x0 = self.segs[0].x0
        self.x1 = max(s.x1 for s in self.segs)
        self.kind = None

    @property
    def spans(self):
        out = []
        for i, s in enumerate(self.segs):
            if i:
                out.append({"font": "NimbusRomNo9L-Regu", "size": 10.0, "text": " ", "chars": [], "bbox": s.bbox,
                            "origin": (s.x0, self.y)})
            out.extend(s.spans)
        return out

    def text(self):
        return " ".join(s.text() for s in self.segs)

    def nonspace_chars(self):
        for s in self.segs:
            for sp in s.spans:
                for c in sp["chars"]:
                    if not c["c"].isspace():
                        yield sp, c

    def col_gaps(self):
        return [self.segs[i + 1].x0 - self.segs[i].x1 for i in range(len(self.segs) - 1)]


def render_runs(spans):
    """Spans -> markdown with inline code/bold/italic."""
    runs = []
    for sp in spans:
        st = style_of(sp) if sp["text"].strip() else None
        t = sp["text"]
        if runs and (st is None or st == runs[-1][0]):
            runs[-1][1] += t
        elif st is None:
            runs.append(["plain", t])
        else:
            runs.append([st, t])
    out = []
    for st, t in runs:
        if st == "plain" or not t.strip():
            out.append(t)
            continue
        lead = t[: len(t) - len(t.lstrip())]
        trail = t[len(t.rstrip()):]
        core = t.strip()
        if st in ("bold", "ital") and re.fullmatch(r"[\W_]+", core):
            out.append(t)
            continue
        if st == "code":
            core = "`" + core.replace("`", "'") + "`"
        elif st == "bold":
            core = "**" + core + "**"
        elif st == "ital":
            core = "*" + core + "*"
        out.append(lead + core + trail)
    s = "".join(out)
    s = re.sub(r"`\s*`", "", s)
    s = s.replace("**  **", " ").replace("****", "")
    return re.sub(r"[ \t]+", " ", s).strip()


def join_lines(parts):
    """Join rendered row strings into a paragraph, undoing end-of-line hyphenation."""
    out = ""
    for p in parts:
        if not out:
            out = p
            continue
        mk = re.search(r"[A-Za-z]-(\*{1,3})$", out)
        if mk and p.startswith(mk.group(1)) and re.match(r"[a-z]", p[len(mk.group(1)):]):
            # bold/italic run broken at a line-end hyphen ("com-**" + "**mand"): one run, one word
            out = out[:-len(mk.group(1)) - 1] + SOFT + p[len(mk.group(1)):]
        elif re.search(r"[A-Za-z]-$", out) and re.match(r"^[a-z]", p) and not out.endswith("`"):
            out = out[:-1] + SOFT + p  # resolved later by resolve_hyphens()
        elif re.search(r"[A-Za-z]-$", out) and re.match(r"^[A-Z]", p) and not out.endswith("`"):
            out = out + p  # Ornstein-Zernike, AMBER-DYES: keep hyphen, no space
        else:
            out = out + " " + p
    return out


def code_line(row, x_ref, cw):
    """Rebuild a monospaced line from character positions. The first character is placed by its
    indent from x_ref; each next one by its gap from the one before, counted in its own width.
    That keeps a line right when it mixes two monospaced sizes (e.g. a command in 10 pt bold with
    a comment in 9 pt), and a space the PDF has between two characters is always kept."""
    chars = []
    for s in row.segs:
        gap = False
        for sp in s.spans:
            for c in sp["chars"]:
                if c["c"].isspace():
                    gap = True
                    continue
                chars.append((c["bbox"][0], c["bbox"][2], c["c"], gap))
                gap = False
    chars.sort(key=lambda t: t[0])
    line = []
    prev_x1 = None
    for x0, x1, ch, gap in chars:
        w = (x1 - x0) if x1 > x0 else cw
        if prev_x1 is None:
            n = max(0, int(round((x0 - x_ref) / cw)))  # indent: in the block's character width
        else:
            n = max(0, int(round((x0 - prev_x1) / w)))
            if gap and n == 0:
                n = 1
        line.extend([" "] * n)
        line.append(ch)
        prev_x1 = x1
    return "".join(line).rstrip()


def first_word_width(row):
    """Width of the first word of a row (up to its first space), or None."""
    x0 = last = None
    for sp in row.segs[0].spans:
        for c in sp.get("chars", []):
            if c["c"].isspace():
                if x0 is not None:
                    return last - x0
            else:
                x0 = c["bbox"][0] if x0 is None else x0
                last = c["bbox"][2]
    return None if x0 is None else last - x0


def char_width(rows, size):
    """Advance of the monospaced font in this block (median character width), else 0.6 em."""
    ws = sorted(c["bbox"][2] - c["bbox"][0] for r in rows for sp in r.spans if is_mono(sp["font"])
                for c in sp.get("chars", []) if not c["c"].isspace() and c["bbox"][2] > c["bbox"][0])
    return ws[len(ws) // 2] if len(ws) >= 5 else size * 0.6


class Converter:
    def __init__(self, path):
        self.doc = pymupdf.open(path)
        self.report = defaultdict(list)
        self.blocks = []  # (kind, level_x, payload, page)

    # ---------- page reading ----------
    def page_rows(self, pno):
        page = self.doc[pno - 1]
        tables = []
        try:
            for t in page.find_tables().tables:
                if t.col_count >= 2 and t.row_count >= 2 and self.real_table(page, t):
                    tables.append(t)
        except Exception as e:  # pragma: no cover
            self.report["table_errors"].append((pno, str(e)))
        tboxes = [pymupdf.Rect(t.bbox) for t in tables]
        iboxes = [pymupdf.Rect(i["bbox"]) for i in page.get_image_info()
                  if (i["bbox"][2] - i["bbox"][0]) > 40 and (i["bbox"][3] - i["bbox"][1]) > 40]
        segs = []
        dropped_fig = 0
        raw = page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_PRESERVE_WHITESPACE)
        for b in raw["blocks"]:
            for ln in b.get("lines", []):
                if ln.get("dir", (1, 0)) != (1, 0) and abs(ln["dir"][0] - 1) > 0.01:
                    dropped_fig += 1
                    continue
                s = Seg(ln)
                s.spans = [sp for sp in s.spans if is_body(sp["font"]) or not sp["text"].strip()]
                if not any(sp["text"].strip() for sp in s.spans):
                    if ln["spans"] and any("".join(c["c"] for c in sp["chars"]).strip() for sp in ln["spans"]
                                           if not sp["font"].startswith("LCIRCLE")):  # frame corners are not figure text
                        dropped_fig += 1
                    continue
                r = pymupdf.Rect(s.bbox)
                cy = (r.y0 + r.y1) / 2
                bl = s.baseline()
                if bl < HEADER_Y or r.y0 > FOOTER_Y:
                    continue
                c = pymupdf.Point((r.x0 + r.x1) / 2, cy)
                if any(tb.contains(c) for tb in tboxes):
                    continue
                if any(ib.contains(c) for ib in iboxes):
                    dropped_fig += 1
                    continue
                vis = "".join(sp["text"] for sp in s.spans).strip()
                if vis and all((not ch.isprintable()) or ch == "\ufffd" for ch in vis if not ch.isspace()):
                    continue
                segs.append(s)
        # group into rows by baseline
        segs.sort(key=lambda s: (s.baseline(), s.x0))
        rows = []
        for s in segs:
            bl = s.baseline()
            if rows and abs(rows[-1][0] - bl) <= 3.5:
                rows[-1][1].append(s)
            else:
                rows.append([bl, [s]])
        rows = [Row(g, pno) for _, g in rows]
        items = [("row", r.y, r) for r in rows]
        for t, tb in zip(tables, tboxes):
            items.append(("table", tb.y0, t))
        for ib in iboxes:
            items.append(("figure", ib.y0, ib))
        if dropped_fig >= 3 and not iboxes:
            ys = [r.y for r in rows]
            items.append(("figure", 0, None))  # placeholder at top; positioned below
            self.report["figure_text_dropped"].append(pno)
        items.sort(key=lambda it: it[1])
        wide = [round(r.x1) for r in rows if r.x1 - r.x0 > 250]
        rm = Counter(wide).most_common(1)[0][0] if wide else 540  # justified right margin (mode)
        lm = 86.4 if pno % 2 else 72.0  # two-sided LaTeX layout: odd pages 86.4 pt, even pages 72 pt
        for r in rows:
            r.rx = r.x0 - lm  # x relative to this page's left margin (odd/even pages differ by 14 pt)
        return items, rm, lm

    @staticmethod
    def real_table(page, t):
        """Reject framed code boxes and framed prose that find_tables reports as tables."""
        cells = [c for r in t.extract() for c in r]
        if not cells:
            return False
        empty = sum(1 for c in cells if not (c or "").strip()) / len(cells)
        mono = tot = 0
        for b in page.get_text("dict", clip=pymupdf.Rect(t.bbox))["blocks"]:
            for ln in b.get("lines", []):
                for sp in ln["spans"]:
                    n = len(sp["text"].strip())
                    tot += n
                    if is_mono(sp["font"]):
                        mono += n
        words = sorted(len((c or "").split()) for c in cells if (c or "").strip())
        med = words[len(words) // 2] if words else 0
        first = "".join((c or "") for c in t.extract()[0])
        if first.lstrip().startswith("\x07") or mono / max(tot, 1) > 0.5 or empty > 0.4:
            return False
        if t.col_count == 2 and (med > 8 or (words and words[-1] > 30)):
            return False  # framed description list (flag + long prose), not a data table
        return True

    @staticmethod
    def term_seg(row):
        """Flag-name column: first segment is a short token in a sans or bold-mono font, then a gap."""
        if len(row.segs) < 2 or row.col_gaps()[0] <= 10:
            return False
        sp = [x for x in row.segs[0].spans if x["text"].strip()]
        if not sp or len(row.segs[0].text().strip()) > 60:
            return False
        return all(x["font"].startswith(("NimbusSanL", "NimbusMonL-Bold", "NimbusMonL-Regu")) for x in sp)

    # ---------- classification ----------
    def classify(self, row, lm=72, rm=540):
        sp = [s for s in row.spans if s["text"].strip()]
        first = sp[0]
        f0 = first["font"]
        ft = row.text().strip()
        nchar = sum(len(s["text"].strip()) for s in sp)
        if re.match(r"^Part [IVX]+\.?$", ft):
            return "skip"  # part-divider pages
        if ("SanL-Bold" in f0 or (is_mono(f0) and first["size"] > 11)) and first["size"] >= 11.5:
            sz = first["size"]
            if sz >= 23:
                return "skip"  # part-divider titles
            return ("h1" if sz >= 19 else "h2" if sz >= 14 else "h3")
        if "SanL-Bold" in f0 and NUM_HEAD_RE.match(ft):
            return "h4"
        mono = sum(len(s["text"].strip()) for s in sp if is_mono(s["font"]))
        if mono == nchar:
            return "code"
        mathc = sum(len(s["text"].strip()) for s in sp if is_math(s["font"]))
        if any(s["font"].startswith("CMEX") for s in sp) or (nchar and mathc / nchar >= 0.4 and nchar > 2):
            return "eq"
        if "SanL-Bold" in f0 and first["size"] < 11.5:
            return "term"
        if len(row.segs) == 1 and all(x["font"].startswith("NimbusSanL-Regu") for x in sp) and \
                re.fullmatch(r"[A-Za-z_][\w()]*", ft):
            return "term"  # flag name alone on its line (e.g. nmropt), value list follows
        if self.term_seg(row):
            return "term"
        small = any(s["size"] < 9 for s in sp)
        centered = row.x0 - lm > 40 and rm - row.x1 > 40
        if centered and (mathc > 0 or small) and nchar < 120:
            return "eqc"  # centred math-like row; run() demotes it if it continues a paragraph
        if re.search(r"\(\d{1,2}\.\d{1,3}\)$", ft) and nchar < 160 and row.x1 > rm - 40:
            return "eqc"  # ends with a right-aligned equation number, e.g. (23.7)
        if centered and nchar <= 6 and not ft.endswith((".", ":")):
            return "eqc"  # fragment of a multi-line display equation
        if all(s["size"] <= 8 for s in sp) and nchar < 40 and centered:
            return "eqsmall"
        if BIB_RE.match(ft) and row.page >= BIB_FIRST_PAGE:
            return "bib"
        if ft.startswith(BULLETS) or (ENUM_RE.match(ft) and style_of(first) == "plain"):
            return "item"
        if len(row.segs) >= 2 and max(row.col_gaps()) > 15:
            return "tablerow"
        return "text"

    # ---------- main ----------
    def run(self, first, last):
        out = []  # list of blocks
        prev_row = None
        cur = None  # current block dict
        pending_page = None
        stack = []  # list item term x positions
        lm = 72

        def close():
            nonlocal cur
            if cur:
                out.append(cur)
            cur = None

        def start(kind, row, **kw):
            nonlocal cur, pending_page
            close()
            cur = {"kind": kind, "rows": [row] if row is not None else [], "page": pending_page,
                   "x": (row.x0 - lm) if row is not None else 0, **kw}
            pending_page = None

        for pno in range(first, last + 1):
            items, rm, lm = self.page_rows(pno)
            pending_page = pno
            prev_y = None
            i = 0
            while i < len(items):
                kind, y, obj = items[i]
                if kind == "table":
                    start("table", None, table=obj)
                    cur["x"] = obj.bbox[0] - lm
                    close()
                    prev_row = None
                    i += 1
                    continue
                if kind == "figure":
                    start("figure", None)
                    close()
                    i += 1
                    continue
                row = obj
                k = self.classify(row, lm, rm)
                row.kind = k
                gap = (row.y - prev_y) if prev_y is not None else None
                prev_y = row.y
                # unruled tables: gather a run
                if k == "tablerow":
                    run_rows = [row]
                    j = i + 1
                    last_y = row.y
                    while j < len(items) and items[j][0] == "row":
                        r2 = items[j][2]
                        k2 = self.classify(r2, lm, rm)
                        if r2.y - last_y > 24:
                            break
                        if k2 == "tablerow" or (k2 in ("text", "code") and r2.x0 - lm > 20 and r2.y - last_y < 15):
                            r2.kind = k2
                            run_rows.append(r2)
                            last_y = r2.y
                            j += 1
                            continue
                        break
                    if sum(1 for r in run_rows if r.kind == "tablerow") >= 2:
                        start("utable", None, trows=run_rows)
                        cur["x"] = min(r.x0 for r in run_rows) - lm
                        close()
                        prev_row = None
                        prev_y = last_y
                        i = j
                        continue
                    k = row.kind = "text"
                if k == "skip":
                    i += 1
                    continue
                if k == "text":
                    sp0 = [x for x in row.spans if x["text"].strip()]
                    nxt = items[i + 1][2] if i + 1 < len(items) and items[i + 1][0] == "row" else None
                    new_block = not (cur and prev_row is not None and prev_row.x1 >= rm - 25 and
                                     (gap is None or gap < 14.5))
                    hanging = nxt is not None and nxt.x0 > row.x0 + 40 and nxt.y - row.y < 20
                    if sp0 and len(sp0) > 1 and sp0[0]["font"].startswith(("NimbusMonL", "NimbusSanL")) and \
                            re.fullmatch(r"[A-Za-z_][\w()]*:?", sp0[0]["text"].strip()) and row.rx < 20 and \
                            (hanging or (new_block and re.match(r"^[A-Z(]", sp0[1]["text"].strip()))):
                        row.term_span = True  # hanging-indent flag entry on one PDF line (e.g. noshakemask)
                        k = row.kind = "term"
                        start("term", row)
                        prev_row = row
                        i += 1
                        continue
                if k.startswith("h"):
                    if cur and cur["kind"] == k and gap is not None and gap < (32 if k == "h1" else 22):
                        cur["rows"].append(row)
                    else:
                        start(k, row)
                    prev_row = row
                    i += 1
                    continue
                if k == "code" and re.fullmatch(r"[A-Za-z_][\w()]*:?", row.text().strip()):
                    nxt = items[i + 1][2] if i + 1 < len(items) and items[i + 1][0] == "row" else None
                    if nxt is None and pno < last:  # value list may start on the next page
                        nitems = self.page_rows(pno + 1)[0]
                        nxt = next((it[2] for it in nitems if it[0] == "row"), None)
                    if nxt is not None and nxt.text().strip().startswith(("=", "<", ">")) and \
                            (nxt.rx if hasattr(nxt, "rx") else 99) > row.rx + 20:
                        row.term_alone = True  # bold-mono flag name alone on its line (igb, itgtmd)
                        k = row.kind = "term"
                        start("term", row)
                        prev_row = row
                        i += 1
                        continue
                if k == "code" and cur and cur["kind"] == "term" and prev_row is not None and \
                        (gap is None or gap < 15) and row.x0 > cur["rows"][0].x0 + 10 and \
                        any(is_mono(sp["font"]) for sp in cur["rows"][0].spans if sp["text"].strip()):
                    cur["rows"].append(row)  # wrapped monospace description of a term (cpptraj style)
                    prev_row = row
                    i += 1
                    continue
                if k == "code":
                    if cur and cur["kind"] == "code" and (gap is None or gap < 40):
                        cur["rows"].append(row)
                    else:
                        start("code", row)
                    prev_row = row
                    i += 1
                    continue
                if k == "eqc":
                    # demote to text when it continues the paragraph above: aligned with it, or a hanging-indent
                    # continuation of a wrapped (full-width) line, e.g. "(default:" / "70 )" in sqm's lists
                    if cur and cur["kind"] in ("text", "term", "item") and prev_row is not None and \
                            (gap is None or gap < 14.5) and \
                            (any(abs(row.x0 - sg.x0) < 12 for sg in prev_row.segs) or
                             (prev_row.x1 >= rm - 25 and row.x0 > prev_row.x0 + 6 and wordy(row))):
                        k = row.kind = "text"
                    else:
                        k = row.kind = "eq"
                if k == "eqsmall":
                    k = row.kind = "eq" if (cur and cur["kind"] == "eq") else "text"
                if k == "eq":
                    if cur and cur["kind"] == "eq" and gap is not None and gap < 30:
                        cur["rows"].append(row)
                    else:
                        start("eq", row)
                    prev_row = row
                    i += 1
                    continue
                if k in ("term", "item", "bib"):
                    start(k, row)
                    prev_row = row
                    i += 1
                    continue
                # plain text row: continuation or new paragraph?
                cont = False
                if cur and cur["kind"] in ("text", "term", "item", "bib") and prev_row is not None:
                    full = prev_row.x1 >= rm - 25
                    if not full and gap is not None and gap < 14.5:
                        # a short row still runs on when the next row's first word could not have
                        # fitted on it (a long unbreakable word: a file name, a URL, a code word)
                        fw = first_word_width(row)
                        full = fw is not None and prev_row.x1 + 3 + fw > rm
                    if gap is None:  # first row on a new page
                        cont = full or bool(re.match(r"^[a-z]", row.text().strip()))
                    else:
                        cont = full and gap < 14.5
                    if cont and cur["kind"] == "text" and 6 < row.rx - prev_row.rx < 20 and prev_row.rx < 30:
                        # indented first line of a new paragraph
                        cont = False
                    if cont and cur["kind"] in ("term", "item", "bib") and row.rx < cur["rows"][0].rx - 3:
                        cont = False
                if cont:
                    cur["rows"].append(row)
                else:
                    start("text", row)
                prev_row = row
                i += 1
        close()
        return out

    # ---------- rendering ----------
    def render(self, blocks):
        lines = []
        stack = []  # term x positions (relative)

        def depth_for(x, is_item):
            while stack and x <= stack[-1] + 14:
                stack.pop()
            d = len(stack)
            if is_item:
                stack.append(x)
            return d

        # Page breaks inside a block. A code block is split at every page break: the fence is closed,
        # the page marker and CODE_CONT follow, and the fence reopens (tools that read code blocks join
        # the parts again). Any other block that runs onto a page on which no block starts is followed
        # by that page's marker, so that every page with text has a marker.
        marked = {b["page"] for b in blocks if b.get("page")}
        emitted = set()
        tail = []

        for b in blocks:
            if tail:
                lines += [""] + [f"<!-- page {p} -->" for p in tail] + [""]
                tail = []
            if b.get("page") and b["page"] not in emitted:
                lines.append(f"<!-- page {b['page']} -->")
                emitted.add(b["page"])
            k = b["kind"]
            if k != "code":
                for r in (b.get("rows") or [])[1:]:
                    if r.page not in marked and r.page not in emitted:
                        emitted.add(r.page)
                        tail.append(r.page)
            if k.startswith("h"):
                stack.clear()
                txt = join_lines([render_runs(r.spans) for r in b["rows"]])
                txt = re.sub(r"\*\*|`", "", txt).strip()
                level = int(k[1])
                if level > 1 and not re.match(r"^\d+(\.\d+)+\.?\s", txt) and not re.match(r"^[A-Z]\.\d", txt):
                    level = 4  # unnumbered display heading (e.g. example titles)
                lines += ["", "#" * level + " " + txt, ""]
                continue
            if k == "figure":
                lines += ["", f"*[Figure omitted; see PDF page {b.get('page') or '?'}]*", ""]
                continue
            x = b["x"]
            if k == "text" and len(b["rows"]) > 1:
                x = min(x, b["rows"][1].x0 - (b["rows"][0].x0 - b["x"]))
            is_item = k in ("term", "item")
            d = depth_for(x, is_item)
            ind = "  " * d
            if k == "code":
                rows = b["rows"]
                x_ref = min(r.rx for r in rows)  # from the page margin: a block can cross from an odd to an even page
                size = Counter(sp["size"] for r in rows for sp in r.spans if sp["text"].strip()).most_common(1)[0][0]
                cw = char_width(rows, size)
                body = []
                prev = None
                pitch = size * 1.15
                for r in rows:
                    if prev is not None and r.page == prev.page:
                        blanks = int(round((r.y - prev.y) / pitch)) - 1
                        body += [""] * max(0, min(blanks, 2))
                    if prev is not None and r.page != prev.page and r.page not in emitted:
                        emitted.add(r.page)
                        while body and not body[-1]:
                            body.pop()
                        body.append(None)  # page break inside the code block
                        body.append(r.page)
                    body.append(code_line(r, x_ref + (r.x0 - r.rx), cw))
                    prev = r
                out = ["", ind + "```"]
                it = iter(body)
                for l in it:
                    if l is None:
                        out += [ind + "```", "", f"<!-- page {next(it)} -->", CODE_CONT, ind + "```"]
                    else:
                        out.append(ind + l if l else "")
                lines += out + [ind + "```", ""]
                continue
            if k == "eq":
                raw = " ".join(re.sub(r"\s+", " ", r.text()).strip() for r in b["rows"])
                raw = "".join(ch if ch.isprintable() else "?" for ch in raw)
                self.report["equations"].append(b["rows"][0].page)
                lines += ["", f"{ind}> **[Equation, PDF p.{b['rows'][0].page}; auto-extracted, check PDF]** {raw}", ""]
                continue
            if k == "table":
                md = self.render_table(b["table"])
                self.report["tables_ruled"].append(b.get("page") or 0)
                lines += [""] + [ind + l for l in md] + [""]
                continue
            if k == "utable":
                md = self.render_utable(b["trows"])
                self.report["tables_unruled"].append(b["trows"][0].page)
                lines += [""] + [ind + l for l in md] + [""]
                continue
            parts = [render_runs(r.spans) for r in b["rows"]]
            txt = join_lines(parts)
            if k == "term":
                r0 = b["rows"][0]
                m = None
                if getattr(r0, "term_alone", False):
                    lines += [ind + "- **" + r0.text().strip().rstrip(":") + "**"]
                    continue
                if getattr(r0, "term_span", False):
                    sp0 = [x for x in r0.spans if x["text"].strip()]
                    term = sp0[0]["text"].strip().rstrip(":")
                    restspans = r0.spans[r0.spans.index(sp0[0]) + 1:]
                    rest = join_lines([render_runs(restspans)] + [render_runs(r.spans) for r in b["rows"][1:]])
                    regular = sp0[0]["font"].startswith(("NimbusSanL-Regu", "NimbusMonL-Regu"))
                    lab = f"`{term}`" if regular else f"**{term}**"
                    lines += [ind + "- " + (lab + ": " + rest).rstrip()]
                    continue
                if self.term_seg(r0):
                    term = re.sub(r"\s+", " ", r0.segs[0].text()).strip()
                    regular = all(x["font"].startswith(("NimbusSanL-Regu", "NimbusMonL-Regu")) for x in r0.segs[0].spans if x["text"].strip())
                    rest = join_lines([" ".join(render_runs(sg.spans) for sg in r0.segs[1:])] +
                                      [render_runs(r.spans) for r in b["rows"][1:]])
                    if re.fullmatch(r"(`[^`]*`\s*)+", rest):
                        rest = re.sub(r"`\s*`", " ", rest).strip("`").strip()
                    lab = f"`{term}`" if regular else f"**{term}**"
                    sep = " " if (term.startswith("=") or not rest) else ": "
                    lines += [ind + "- " + (lab + sep + rest).rstrip()]
                    continue
                if len(b["rows"]) == 1 and " " in r0.text().strip() and not r0.text().strip().startswith(("=", "<", ">")) and \
                        all("SanL-Bold" in x["font"] for x in r0.spans if x["text"].strip()):
                    stack.clear()  # bold run-in heading such as "&general namelist variables"
                    lines += ["", "**" + re.sub(r"\s+", " ", r0.text()).strip() + "**", ""]
                    continue
                if len(r0.segs) == 1 and all(x["font"].startswith("NimbusSanL-Regu") for x in r0.spans if x["text"].strip()):
                    lines += [ind + "- `" + re.sub(r"\s+", " ", r0.text()).strip() + "`"]
                    continue
                m = re.match(r"^\*\*(.+?)\*\*\s*(.*)$", txt)
                if m:
                    term, rest = m.group(1).strip(), m.group(2).strip()
                    if re.fullmatch(r"(`[^`]*`\s*)+", rest):
                        rest = re.sub(r"`\s*`", " ", rest).strip("`").strip()
                    if not rest or term.startswith("=") or rest[0] in ",.;:)(":
                        txt = f"**{term}** {rest}".rstrip()
                    else:
                        txt = f"**{term}**: {rest}"
                lines += [ind + "- " + txt]
                continue
            if k == "item":
                t = txt
                for bl in BULLETS:
                    if t.startswith(bl):
                        t = "- " + t[len(bl):].strip()
                        break
                else:
                    m = ENUM_RE.match(t)
                    if m:
                        lab = m.group(1).strip("()")
                        t = (lab.rstrip(".)") + ". " if lab[:-1].isdigit() or lab.isdigit() else "- (" + lab.rstrip(".)") + ") ") + t[m.end():]
                lines += [ind + t]
                continue
            if k == "bib":
                lines += ["", txt]
                continue
            # text paragraph
            lines += ["", ind + txt if d else txt, ""]
        if tail:
            lines += [""] + [f"<!-- page {p} -->" for p in tail]
        md = "\n".join(lines)
        md = re.sub(r"\n{3,}", "\n\n", md)
        return md

    def render_table(self, t):
        rows = t.extract()
        clean = []
        for r in rows:
            cells = []
            for c in r:
                c = (c or "").replace("-\n", "").replace("\n", " ")
                cells.append(re.sub(r"\s+", " ", c).replace("|", "\\|").strip())
            if any(cells):
                clean.append(cells)
        if not clean:
            return []
        n = max(len(r) for r in clean)
        clean = [r + [""] * (n - len(r)) for r in clean]
        out = ["| " + " | ".join(clean[0]) + " |", "|" + "---|" * n]
        out += ["| " + " | ".join(r) + " |" for r in clean[1:]]
        return out

    def render_utable(self, trows):
        template = max((r for r in trows if r.kind == "tablerow"), key=lambda r: len(r.segs))
        cols = [(s.x0, s.x1) for s in template.segs]

        def col_of(seg):
            cx = (seg.x0 + seg.x1) / 2
            best, bd = 0, 1e9
            for ci, (a, b) in enumerate(cols):
                ov = min(seg.x1, b) - max(seg.x0, a)
                dist = -ov if ov > 0 else abs(cx - (a + b) / 2)
                if dist < bd:
                    best, bd = ci, dist
            return best

        table = []
        for r in trows:
            if r.kind == "tablerow" or not table:
                cells = [""] * len(cols)
                for s in r.segs:
                    ci = col_of(s)
                    cells[ci] = (cells[ci] + " " + render_runs(s.spans)).strip()
                table.append(cells)
            else:
                for s in r.segs:
                    ci = col_of(s)
                    table[-1][ci] = join_lines([table[-1][ci], render_runs(s.spans)]).strip()
        table = [[c.replace("|", "\\|") for c in row] for row in table]
        n = len(cols)
        out = ["| " + " | ".join(table[0]) + " |", "|" + "---|" * n]
        out += ["| " + " | ".join(r) + " |" for r in table[1:]]
        return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    report_path = None
    if "--report" in sys.argv:
        report_path = sys.argv[sys.argv.index("--report") + 1]
        args = [a for a in args if a != report_path]
    pdf, out = args[0], args[1]
    first, last = (int(args[2]), int(args[3])) if len(args) >= 4 else (15, 1102)
    c = Converter(pdf)
    blocks = c.run(first, last)
    md = resolve_hyphens(c.render(blocks))
    with open(out, "w") as fh:
        fh.write(md + "\n")
    if report_path:
        with open(report_path, "w") as fh:
            json.dump({k: v for k, v in c.report.items()}, fh)


if __name__ == "__main__":
    main()
