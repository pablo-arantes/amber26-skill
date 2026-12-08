#!/usr/bin/env python3
"""Check Amber input files against the Amber26 Reference Manual (references/flags.json).

Every finding names the manual section and PDF page it rests on.
  ERROR  the program rejects this, or the manual says it is not supported (for the chosen engine)
  WARN   a documented requirement or recommendation is not met; check before running
  NOTE   advisory: worth a look, not wrong by itself

Kinds of input (detected from the content; force with --kind):
  mdin     sander / pmemd input: title, namelists (&cntrl, &ewald, &wt, ...), redirections, GROUP input
  mmpbsa   MMPBSA.py input (&general, &gb, &pb, &rism, &nmode, &decomp)
  disang   NMR restraint file (&rst, ...), as read through DISANG=
  namelist any other namelist file (sqm, rism1d, mdgx, gbnsr6, ...): unknown names only
  cpptraj  cpptraj script: command names
  tleap    tleap/LEaP script: command names

Examples:
  check_input.py md.in                       checks valid for sander and pmemd alike
  check_input.py md.in --engine pmemd.cuda   + what pmemd lacks (24.2) and the GPU limits (24.6.1)
  check_input.py prod.in --engine pmemd.cuda --prmtop sys.parm7 --inpcrd equil.rst7
                                            + HMR time-step check, atom count, GPU box >= 3x cutoff
  check_input.py templates/*.in --json
Exit status: 1 if any ERROR, else 0. Names the manual does not document are reported, never guessed.
"""
import argparse
import difflib
import json
import math
import operator
import re
import sys
from collections import defaultdict
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
FLAGS = SKILL / "references" / "flags.json"

MDIN_PROGRAMS = {"mdin", "mdin (pmemd)", "mdin (gem.pmemd)", "pbsa / sander (ipb>0)"}
FAMILY_PROGRAMS = {"mdin": MDIN_PROGRAMS, "mmpbsa": {"MMPBSA.py"}, "disang": {"NMR restraint file"}}
GPU = {"pmemd.cuda", "pmemd.cuda.MPI", "pmemd.hip", "pmemd.hip.MPI"}
PMEMD = {"pmemd", "pmemd.MPI"} | GPU
SANDER = {"sander", "sander.MPI", "sander.LES", "sander.LES.MPI"}
LOGICAL = {"t", "f", ".t.", ".f.", ".true.", ".false."}


# ----------------------------------------------------------------------------------------------
# manual data
# ----------------------------------------------------------------------------------------------
class Manual:
    def __init__(self):
        if not FLAGS.is_file():
            sys.exit("references/flags.json not found: build the references first with python3 tools/build_references.py /path/to/Amber26.pdf (see README.md).")
        self.E = json.load(open(FLAGS, encoding="utf-8"))["entries"]
        self.nl = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))  # family -> &namelist -> name -> entries
        self.nl_any = defaultdict(list)                     # &namelist -> entries (any program)
        for e in self.E:
            ctx = (e.get("context") or "").lower()
            if not ctx.startswith("&") or e["kind"] not in ("namelist_variable", "keyword"):
                continue
            fam = next((f for f, ps in FAMILY_PROGRAMS.items() if e["program"] in ps), e["program"])
            for n in [e["name"]] + list(e.get("aliases") or []):
                key = re.sub(r"\(.*\)$", "", n).lower()
                self.nl[fam][ctx][key].append(e)
            self.nl_any[ctx].append(e)
        self.redirect = {e["name"] for e in self.E if e.get("context") == "file redirection (TYPE=filename)"}
        self.commands = defaultdict(dict)  # program -> lower name -> entry
        for e in self.E:
            if e["kind"] == "command" and e["program"] in ("cpptraj", "tleap"):
                for n in [e["name"]] + list(e.get("aliases") or []):
                    self.commands[e["program"]].setdefault(n.lower(), e)

    def entries(self, fam, ctx, name):
        return self.nl.get(fam, {}).get(ctx, {}).get(name.lower(), [])

    def default(self, fam, ctx, name, section_prefix=None):
        for e in self.entries(fam, ctx, name):
            if section_prefix and not (e.get("section") or "").startswith(section_prefix):
                continue
            if e.get("default") is not None and not e.get("default_conditional"):
                return e["default"]
        return None


def fv(x):
    """A number as the user would write it: 1000001, 0.002 (not 1e+06)."""
    return str(int(x)) if x is not None and float(x).is_integer() and abs(x) < 1e15 else f"{x:g}"


def cite(e):
    return f"§{e.get('section')} p.{e.get('page')}" if e else ""


# ----------------------------------------------------------------------------------------------
# reading namelist files
# ----------------------------------------------------------------------------------------------
# opening quote -> closing quote; the typographic ones come from text copied out of the PDF manual
# (reported as errors, but parsed as quotes so that a '/' inside them does not end the namelist)
QUOTES = {"'": "'", '"': '"', "’": "’", "‘": "’", "“": "”", "”": "”"}


def strip_comment(line):
    """Drop a '!' comment that is outside quotes."""
    q = None
    for i, ch in enumerate(line):
        if q:
            if ch == q:
                q = None
        elif ch in QUOTES:
            q = QUOTES[ch]
        elif ch == "!":
            return line[:i]
    return line


def mask_quotes(s):
    """Same-length copy of s with the inside of quoted strings blanked (so '=' or '/' in them is ignored)."""
    out, q = [], None
    for ch in s:
        if q:
            out.append(ch if ch == q else "x")
            if ch == q:
                q = None
        elif ch in QUOTES:
            q = QUOTES[ch]
            out.append(ch)
        else:
            out.append(ch)
    return "".join(out), q is not None


class Assign:
    def __init__(self, name, sub, raw, line):
        self.name, self.sub, self.raw, self.line = name, sub, raw, line
        self.values = split_values(raw)

    @property
    def first(self):
        return self.values[0] if self.values else ""


def split_values(raw):
    vals, cur, q = [], "", None
    for ch in raw:
        if q:
            cur += ch
            if ch == q:
                q = None
        elif ch in QUOTES:
            q = QUOTES[ch]
            cur += ch
        elif ch in ", \t\n":
            if cur:
                vals.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        vals.append(cur)
    out = []
    for v in vals:
        m = re.fullmatch(r"(\d+)\*(.+)", v)  # repeat factor 25*3.1415
        out += [m.group(2)] * min(int(m.group(1)), 1000) if m else [v]
    return out


def vtype(v):
    if v[:1] in QUOTES:
        return "str"
    if v.lower() in LOGICAL:
        return "logical"
    if re.fullmatch(r"[+-]?\d+", v):
        return "int"
    if re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)([eEdD][+-]?\d+)?", v):
        return "float"
    return "word"


def num(v):
    try:
        return float(v.lower().replace("d", "e"))
    except (ValueError, AttributeError):
        return None


class Namelist:
    def __init__(self, name, line):
        self.name, self.line, self.text, self.lines, self.closed = name, line, "", [], False
        self.assigns = []


def parse_namelist_file(text, style="fortran"):
    """Title lines, namelist blocks, and the other lines (redirections, GROUP input) with line numbers.
    style "fortran": '!' starts a comment (sander/pmemd and the other Fortran programs).
    style "mmpbsa": a line whose first non-blank character is '#' is a comment (40.3.1); in-line '#' is kept
    so that check_mmpbsa can report it."""
    title, blocks, other = [], [], []
    cur = None
    inline_hash = []
    for i, raw in enumerate(text.split("\n"), 1):
        if style == "mmpbsa":
            ln = "" if raw.lstrip().startswith("#") else raw
            masked_ln, _ = mask_quotes(ln)
            if "#" in masked_ln:
                inline_hash.append(i)
                ln = ln[:masked_ln.index("#")]
        else:
            ln = strip_comment(raw)
        rest = ln
        while True:
            if cur is None:
                m = re.match(r"^\s*&([A-Za-z_]\w*)", rest)
                if not m or m.group(1).lower() == "end":
                    if rest.strip():
                        (other if blocks else title).append((i, raw.rstrip()))
                    break
                cur = Namelist("&" + m.group(1).lower(), i)
                rest = rest[m.end():]
            masked, _ = mask_quotes(rest)
            mt = re.search(r"/|&end\b", masked, re.I)
            seg = rest[:mt.start()] if mt else rest
            cur.lines.append((len(cur.text), i))
            cur.text += seg + "\n"
            if mt:
                cur.closed = True
                cur.amp_end = i if mt.group(0).lower() == "&end" else None
                blocks.append(cur)
                cur = None
                rest = rest[mt.end():]
                # the rest of the line after the terminator is not read, unless another namelist starts there
                if not re.match(r"^\s*&(?!end\b)[A-Za-z_]", rest, re.I):
                    break
            else:
                break
    if cur is not None:
        blocks.append(cur)
    for b in blocks:
        masked, _ = mask_quotes(b.text)
        ms = list(re.finditer(r"(?<![\w%.])([A-Za-z_]\w*)\s*(\([^()=]*\))?\s*=", masked))
        for k, m in enumerate(ms):
            end = ms[k + 1].start() if k + 1 < len(ms) else len(b.text)
            raw = b.text[m.end():end].strip().rstrip(",").strip()
            line = max((ln for off, ln in b.lines if off <= m.start()), default=b.line)
            x = Assign(m.group(1), m.group(2), raw, line)
            x.comma = b.text[m.end():end].rstrip().endswith(",")
            b.assigns.append(x)
        lead = masked[:ms[0].start()] if ms else masked
        if lead.strip().strip(","):
            b.lead = lead.strip()
    return title, blocks, other, inline_hash


# ----------------------------------------------------------------------------------------------
# findings
# ----------------------------------------------------------------------------------------------
class Report:
    def __init__(self, path):
        self.path, self.items = path, []

    def add(self, sev, line, msg, ref=""):
        self.items.append({"severity": sev, "line": line, "message": msg, "manual": ref})

    @property
    def errors(self):
        return sum(1 for x in self.items if x["severity"] == "ERROR")

    def text(self):
        out = [f"== {self.path}"]
        order = {"ERROR": 0, "WARN": 1, "NOTE": 2}
        for x in sorted(self.items, key=lambda x: (order[x["severity"]], x["line"] or 0)):
            loc = f"line {x['line']}: " if x["line"] else ""
            ref = f"  [{x['manual']}]" if x["manual"] else ""
            out.append(f"{x['severity']:5} {loc}{x['message']}{ref}")
        n = defaultdict(int)
        for x in self.items:
            n[x["severity"]] += 1
        out.append(f"   {n['ERROR']} error(s), {n['WARN']} warning(s), {n['NOTE']} note(s)")
        return "\n".join(out)


# ----------------------------------------------------------------------------------------------
# generic namelist checks
# ----------------------------------------------------------------------------------------------
def string_like(entries):
    for e in entries:
        d = (e.get("description") or "")
        if e["name"].lower().endswith("mask") or re.search(r"\b[Ss]tring\b|file name|filename|in ambmask format", d[:300]):
            return True
        if isinstance(e.get("default"), str) and e["default"][:1] in "'\"’“":
            return True
    return False


def numeric_like(entries):
    vals = [v["value"] for e in entries for v in e.get("values") or []]
    dfl = [e.get("default") for e in entries if e.get("default") is not None]
    toks = vals + dfl
    return bool(toks) and all(num(str(t).split()[0].replace(",", "")) is not None for t in toks if str(t).strip())


def value_ok(given, documented):
    """documented: list of value strings ('0', '> 0', 'T', ...). None = cannot judge."""
    g = num(given)
    simple = []
    for d in documented:
        d = d.strip().strip("'\"")
        m = re.fullmatch(r"(<=|>=|<|>|≤|≥)\s*([+-]?[\d.]+)", d)
        if m:
            if g is None:
                return None
            x = float(m.group(2))
            op = {"<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge,
                  "≤": operator.le, "≥": operator.ge}[m.group(1)]
            if op(g, x):
                return True
            continue
        if re.fullmatch(r"[+-]?\d+(\.\d*)?|[A-Za-z_.]+", d):
            simple.append(d)
        else:
            return None  # ranges, prose: do not judge
    for d in simple:
        if g is not None and num(d) is not None and abs(g - num(d)) < 1e-12:
            return True
        if d.lower() == given.strip("'\"").lower():
            return True
    return False if simple or documented else None


def check_namelists(rep, man, fam, blocks, kind_label):
    known_nl = set(man.nl.get(fam, {}))
    amp = [b.amp_end for b in blocks if getattr(b, "amp_end", None)]
    if amp:
        rep.add("NOTE", amp[0], "namelist ended with '&end' (line " + ", ".join(map(str, amp)) + "): the manual calls this "
                "common in older inputs but non-standard-conforming; '/' is the standard ending", "§23.4 p.432")
    for b in blocks:
        if not b.closed:
            rep.add("ERROR", b.line, f"{b.name} is not terminated: end it with '/' (or the older '&end')", "§23.4 p.432")
        if getattr(b, "lead", None):
            rep.add("ERROR", b.line, f"text in {b.name} that is not a name=value assignment: {b.lead[:60]!r}", "§23.4 p.431")
        if b.name not in known_nl:
            elsewhere = sorted({e["program"] for e in man.nl_any.get(b.name, [])})
            close = difflib.get_close_matches(b.name, sorted(known_nl), n=3, cutoff=0.6)
            msg = f"namelist {b.name} is not documented for {kind_label}"
            if elsewhere:
                msg += f" (it is documented for: {', '.join(elsewhere)})"
            elif close:
                msg += f"; did you mean {', '.join(close)}?"
            rep.add("ERROR", b.line, msg)
            continue
        names = man.nl[fam][b.name]
        seen = {}
        for a in b.assigns:
            key = a.name.lower()
            if key in seen and not a.sub:
                rep.add("WARN", a.line, f"{a.name} is set twice in {b.name} (line {seen[key]}); the later value may "
                        "overwrite the earlier one", "§23.4 p.431")
            seen.setdefault(key, a.line)
            ents = names.get(key)
            if not ents and fam == "mmpbsa":
                # 40.3.1: a variable is matched by the shortest unique prefix of at least 4 characters
                # (the whole name when it has fewer than 4)
                cands = sorted(n for n in names if n.startswith(key) and (len(key) >= 4 or n == key))
                if len(cands) == 1:
                    rep.add("NOTE", a.line, f"{a.name} is read as {cands[0]} (MMPBSA.py matches unique prefixes of 4 or "
                            "more characters)", "§40.3.1 p.953")
                    ents = names[cands[0]]
                elif len(cands) > 1:
                    rep.add("ERROR", a.line, f"{a.name} is ambiguous: it is a prefix of {', '.join(cands)}", "§40.3.1 p.953")
                    continue
            if not ents and fam == "mmpbsa" and b.name == "&pb":
                pb = man.entries("mdin", "&pb", key) or man.entries("mdin", "&cntrl", key)
                pb = [e for e in pb if e["program"] == "pbsa / sander (ipb>0)"]
                if pb:
                    rep.add("NOTE", a.line, f"{a.name} is not in the MMPBSA.py &pb list, but it is a pbsa option ({cite(pb[0])}); "
                            "§40.3.1 points to Chapter 6 for \"these and other options\" and its membrane example sets "
                            "such options", "§40.3.1 p.956")
                    continue
            if not ents:
                other = sorted(n for n, es in man.nl[fam].items() if key in es)
                close = difflib.get_close_matches(key, list(names), n=4, cutoff=0.75)
                msg = f"{a.name} is not a documented {b.name} variable"
                if other:
                    msg += f"; the manual documents it in {', '.join(other)}"
                elif close:
                    msg += f"; close names: {', '.join(close)}"
                rep.add("ERROR", a.line, msg + " (Amber26 manual; check with scripts/lookup.py)")
                continue
            if all(e.get("source") == "sample input only" for e in ents):
                rep.add("NOTE", a.line, f"{a.name} appears only in a sample input in the manual ({cite(ents[0])}); "
                        "it has no definition there")
            if not a.values:
                rep.add("ERROR", a.line, f"{a.name}= has no value", "§23.4 p.431")
                continue
            if re.search(r"[‘’“”]", a.raw):
                rep.add("ERROR", a.line, f"{a.name}: typographic quotes in '{a.raw[:40]}'; use ASCII quotes ' or \" "
                        "(the PDF manual prints quotes in its sample inputs as ’ ’)", "§23.4 p.432")
                continue
            if any("(" in v or ")" in v for v in a.values if vtype(v) != "str"):
                rep.add("ERROR", a.line, f"{a.name}: '{a.raw[:50]}' contains text in parentheses; the manual's sample "
                        "inputs annotate lines that way, but it is not valid namelist input", "§23.3 p.431, §23.4")
                continue
            t = vtype(a.first)
            if t == "word" and string_like(ents):
                rep.add("ERROR", a.line, f"{a.name}: string constants must be in single quotes, e.g. {a.name}='{a.first}'",
                        "§23.4 p.432")
            elif t == "str" and numeric_like(ents) and not string_like(ents):
                rep.add("WARN", a.line, f"{a.name} is numeric in the manual but given as a quoted string", cite(ents[0]))
            # the family's own definition governs its value list: for mdin, ntx is 1 or 5 (§23.6.2), and the
            # pbsa list for the same name (1, 2; §6.2.2, sander with ipb>0) must not widen or replace it
            val_ents = [e for e in ents if e.get("values")]
            val_ents = [e for e in val_ents if e.get("program") == fam] or val_ents
            doc_vals = [v["value"] for e in val_ents for v in e["values"]]
            if doc_vals and len(a.values) == 1 and not a.sub and t in ("int", "float", "logical", "str"):
                ok = value_ok(a.first, doc_vals)
                if ok is False:
                    src = val_ents[0]
                    others = [cite(e) for e in ents if not e.get("values")]
                    msg = (f"{a.name}={a.first} is not among the values listed in {cite(src)}: "
                           f"{', '.join(dict.fromkeys(v.strip() for v in doc_vals))}")
                    if others:
                        msg += f" (also documented in {', '.join(others)}, without a value list)"
                    rep.add("WARN", a.line, msg)


# ----------------------------------------------------------------------------------------------
# mdin rules (sander / pmemd)
# ----------------------------------------------------------------------------------------------
class Cntrl:
    """Values in &cntrl (and other namelists), with manual defaults."""

    def __init__(self, man, blocks):
        self.man = man
        self.set = {}   # (namelist, name) -> Assign
        for b in blocks:
            for a in b.assigns:
                self.set[(b.name, a.name.lower())] = a
        self.blocks = blocks

    def given(self, name, nl="&cntrl"):
        return (nl, name) in self.set

    def line(self, name, nl="&cntrl"):
        a = self.set.get((nl, name))
        return a.line if a else None

    def raw(self, name, nl="&cntrl"):
        a = self.set.get((nl, name))
        return a.first.strip("'\"") if a else None

    def num(self, name, nl="&cntrl", default=None):
        a = self.set.get((nl, name))
        if a is not None:
            v = num(a.first)
            return v if v is not None else default
        d = self.man.default("mdin", nl, name)
        v = num(str(d).split()[0]) if d is not None else None
        return v if v is not None else default


def read_prmtop(path):
    """Masses, atomic numbers / names and box from an Amber prmtop (ASCII)."""
    flags, cur = {}, None
    with open(path, errors="replace") as fh:
        for ln in fh:
            if ln.startswith("%FLAG"):
                cur = ln.split()[1]
                flags[cur] = []
            elif ln.startswith("%FORMAT") or ln.startswith("%VERSION") or ln.startswith("%COMMENT"):
                if ln.startswith("%FORMAT") and cur:
                    flags[cur + "__fmt"] = ln.strip()
            elif cur:
                flags[cur].append(ln.rstrip("\n"))

    def fixed(name, width):
        out = []
        for ln in flags.get(name, []):
            out += [ln[i:i + width] for i in range(0, len(ln), width) if ln[i:i + width].strip()]
        return out
    masses = [float(x) for x in fixed("MASS", 16)]
    atnum = [int(x) for x in fixed("ATOMIC_NUMBER", 8)] if "ATOMIC_NUMBER" in flags else None
    names = [x.strip() for x in fixed("ATOM_NAME", 4)]
    box = [float(x) for x in fixed("BOX_DIMENSIONS", 16)] if "BOX_DIMENSIONS" in flags else None
    return {"masses": masses, "atnum": atnum, "names": names, "box": box}


def read_box(path):
    """(a, b, c, alpha, beta, gamma) from an ASCII inpcrd/restrt (last line) or a NetCDF restart."""
    raw = open(path, "rb").read(4)
    if raw[:3] == b"CDF" or raw[:4] == b"\x89HDF":
        try:
            from scipy.io import netcdf_file
            with netcdf_file(path, "r", mmap=False) as nc:
                return [float(x) for x in nc.variables["cell_lengths"][:]] + \
                       [float(x) for x in nc.variables["cell_angles"][:]]
        except Exception as ex:  # no scipy, NetCDF4/HDF5 file, or no box
            raise ValueError(f"cannot read the box from this NetCDF file ({ex.__class__.__name__}); "
                             "convert it with cpptraj to an ASCII restart, or pass --box a,b,c,alpha,beta,gamma")
    lines = [ln for ln in open(path, errors="replace").read().split("\n") if ln.strip()]
    vals = [float(lines[-1][i:i + 12]) for i in range(0, len(lines[-1].rstrip()), 12)]
    if len(vals) != 6:
        raise ValueError("the last line of this coordinate file is not a box line (6 numbers)")
    return vals


def box_widths(a, b, c, al, be, ga):
    """Perpendicular widths of a triclinic cell (the smallest distance between opposite faces)."""
    al, be, ga = (math.radians(x) for x in (al, be, ga))
    ax = (a, 0.0, 0.0)
    bx = (b * math.cos(ga), b * math.sin(ga), 0.0)
    cx_ = c * math.cos(be)
    cy = c * (math.cos(al) - math.cos(be) * math.cos(ga)) / math.sin(ga)
    cz = math.sqrt(max(c * c - cx_ * cx_ - cy * cy, 0.0))
    cv = (cx_, cy, cz)

    def cross(u, v):
        return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])

    def norm_(u):
        return math.sqrt(sum(x * x for x in u))
    vol = abs(sum(x * y for x, y in zip(ax, cross(bx, cv))))
    return [vol / norm_(cross(bx, cv)), vol / norm_(cross(cv, ax)), vol / norm_(cross(ax, bx))]


def check_mdin(rep, man, title, blocks, other, a):
    eng = a.engine
    names = [b.name for b in blocks]
    if not title:
        rep.add("WARN", 1, "the file starts with a namelist; sander/pmemd input starts with one or more title lines "
                "before &cntrl", "§23.5 p.432")
    if "&cntrl" not in names:
        rep.add("ERROR", None, "no &cntrl namelist (it is required)", "§23.5 p.432")
        return
    c = Cntrl(man, blocks)
    L = c.line
    imin, ntc, ntf = c.num("imin", default=0), c.num("ntc", default=1), c.num("ntf", default=1)
    dt, ntt, ntb, ntp = c.num("dt", default=0.001), c.num("ntt", default=0), c.num("ntb"), c.num("ntp", default=0)
    igb, irest, ntx = c.num("igb", default=0), c.num("irest", default=0), c.num("ntx", default=1)
    ntr, nmropt = c.num("ntr", default=0), c.num("nmropt", default=0)
    if c.num("jar", default=0) == 1 and nmropt == 0:
        nmropt = 1  # "Note that jar=1 internally sets nmropt=1" (27.6.2 p.621)
    md = imin == 0

    # --- SHAKE / ntf / time step -----------------------------------------------------------
    if ntc == 2 and ntf != 2:
        rep.add("WARN", L("ntf") or L("ntc"), f"ntc=2 with ntf={fv(ntf)}: the manual pairs ntf=2 with ntc=2 "
                "(\"typically NTF = NTC\")", "§23.6.9 p.442, §23.7.1 p.458")
    if ntc == 3 and ntf != 3:
        rep.add("WARN", L("ntf") or L("ntc"), f"ntc=3 with ntf={fv(ntf)}: ntf=3 is the setting to use with ntc=3", "§23.7.1 p.458")
    if md:
        hmr = None
        if a.prmtop_info:
            m, z = a.prmtop_info["masses"], a.prmtop_info["atnum"]
            hs = [m[i] for i in range(len(m)) if (z[i] == 1 if z else a.prmtop_info["names"][i].startswith("H"))]
            # repartitioned hydrogens weigh ~3.024 Da (ParmEd default); water H usually keep 1.008 (no dowater),
            # so look for any heavy hydrogen rather than at the average
            hmr = any(x > 1.5 for x in hs) if hs else None
        if ntc >= 2 and dt > 0.002:
            if dt > 0.004:
                rep.add("WARN", L("dt"), f"dt={dt:g} ps exceeds .004, the limit the manual gives even with SHAKE + "
                        "hydrogen mass repartitioning", "§23.6.6 p.437")
            elif hmr is False:
                rep.add("WARN", L("dt"), f"dt={dt:g} ps with SHAKE needs hydrogen mass repartitioning (up to .004), "
                        "but the hydrogens in --prmtop have standard masses (use ParmEd HMassRepartition)",
                        "§23.6.6 p.437, §15.2.2.25 p.311")
            elif hmr is None:
                rep.add("NOTE", L("dt"), f"dt={dt:g} ps: above the .002 SHAKE maximum, allowed up to .004 only with hydrogen "
                        "mass repartitioning (pass --prmtop to check the masses)", "§23.6.6 p.437")
        if ntc == 1 and dt > 0.001:
            rep.add("WARN", L("dt"), f"dt={dt:g} ps without SHAKE (ntc=1): the recommended maximum is .001",
                    "§23.6.6 p.437")
        nrespa = c.num("nrespa", default=1)
        if nrespa > 1 and nrespa * dt > 0.004 + 1e-12:
            rep.add("WARN", L("nrespa"), f"nrespa*dt = {nrespa * dt * 1000:g} fs > 4 fs: the manual says the simulation "
                    "becomes less stable", "§23.6.6 p.438")

    # --- thermostat / barostat / periodicity ----------------------------------------------------
    gamma = c.num("gamma_ln", default=0)
    if md and ntt == 3 and gamma == 0:
        rep.add("WARN", L("gamma_ln") or L("ntt"), "ntt=3 with gamma_ln=0" + ("" if c.given("gamma_ln") else " (the default)")
                + ": the manual says this is the same as setting ntt=0; set gamma_ln (it suggests values around 2 to 5 "
                "ps^-1)", "§23.6.7 p.438, p.440")
    if md and ntt in (9, 10) and gamma <= 0:
        rep.add("ERROR", L("gamma_ln") or L("ntt"), f"ntt={fv(ntt)} needs gamma_ln > 0 (the manual says it must be > 0)",
                "§23.6.7 p.440")
    if ntp > 0 and ntb is not None and c.given("ntb") and ntb != 2:
        rep.add("WARN", L("ntb"), f"ntp={fv(ntp)} with ntb={fv(ntb)}: constant pressure needs ntb=2 (its default when ntp > 0)",
                "§23.7.1 p.458, §23.6.8 p.441")
    if ntb == 2 and c.given("ntb") and ntp == 0:
        rep.add("WARN", L("ntb"), "ntb=2 (constant pressure) with ntp=0: ntp must be 1, 2 or 3 for constant pressure",
                "§23.6.8 p.441")
    if igb > 0 and c.given("ntb") and ntb not in (None, 0):
        rep.add("WARN", L("ntb"), f"igb={fv(igb)} (generalized Born) with ntb={fv(ntb)}: ntb=0 (no periodicity) is the "
                "setting for igb > 0", "§23.7.1 p.458")
    if igb > 0 and ntp > 0:
        rep.add("WARN", L("ntp"), "constant pressure (ntp > 0) with generalized Born (igb > 0)", "§23.7.1 p.458")
    if ntp == 2 and a.box and any(abs(x - 90.0) > 1e-3 for x in a.box[3:]):
        rep.add("WARN", L("ntp"), "ntp=2 (anisotropic scaling) should only be used with orthogonal boxes (all angles "
                "90 degrees); the box has angles " + ", ".join(f"{x:g}" for x in a.box[3:]), "§23.6.8 p.441")

    # --- restart ---------------------------------------------------------------------------------
    if md and irest == 1 and ntx < 4:
        rep.add("ERROR", L("ntx") or L("irest"), f"irest=1 with ntx={fv(ntx)}"
                + ("" if c.given("ntx") else " (the default)") + ": the manual says ntx must be 5 when irest=1, "
                "because a restart needs the velocities", "§23.6.2 p.434")
    if md and irest == 0 and ntx == 5:
        rep.add("NOTE", L("ntx"), "ntx=5 with irest=0: velocities are read but the run starts as a new simulation "
                "(see irest=0)", "§23.6.2 p.434")

    # --- restraints ----------------------------------------------------------------------------------
    group_lines = [(i, s) for i, s in other if not re.match(r"^\s*[A-Za-z]+\s*=", s)]
    if ntr == 1:
        if not c.given("restraintmask") and not group_lines:
            rep.add("WARN", L("ntr"), "ntr=1 but no restraintmask and no GROUP input after the namelists",
                    "§23.6.4 p.436, §25.2")
        pme = igb == 0 and c.num("ipb", default=0) == 0 and ntb != 0  # netfrc belongs to PME (&ewald, 23.7.2)
        if md and pme and c.num("netfrc", "&ewald", default=1) != 0:  # minimization sets netfrc=0 itself (23.7.2 p.464)
            rep.add("NOTE", L("ntr"), "ntr=1: the manual says to also set netfrc=0 (in &ewald)", "§23.6.4 p.436, §23.7.2 p.464")
        rep.add("NOTE", L("ntr"), "ntr=1 reads reference coordinates from the refc file: pass -ref on the command line",
                "§23.6.4 p.436, §23.2 p.429")

    # --- masks: '@H' is one atom name, not "hydrogens" ----------------------------------------------
    # "[@H=] would match all atom names starting with H (which are effectively all hydrogens)" and
    # "[!@H=] all heavy atoms" (25.1.1 p.514). A bare '@H' (not followed by '=', a name character or a
    # list comma) selects only atoms named exactly H, so '!@H' keeps every other hydrogen selected.
    for (nl, nm), asg in c.set.items():
        if nm.endswith("mask") and asg.first and re.search(r"@H(?![\w=*?'+,-])", asg.first.strip("'\""), re.I):
            rep.add("NOTE", asg.line, f"{nm} uses '@H', which selects only atoms named H; for all hydrogens the "
                    "manual uses '@H=' (names starting with H), e.g. '!@H=' for heavy atoms", "§25.1.1 p.514")

    # --- &wt / redirections ------------------------------------------------------------------------
    wt = [b for b in blocks if b.name == "&wt"]
    has_end = any((x.raw or "").strip("'\" ").upper() == "END" for b in wt for x in b.assigns if x.name.lower() == "type")
    if nmropt > 0 and not has_end:
        rep.add("ERROR", L("nmropt"), f"nmropt={fv(nmropt)} but no &wt type='END' / : the &wt namelists are read until "
                "one with TYPE=END", "§23.9 p.468, §23.5 p.432")
    if nmropt == 0 and wt:
        rep.add("WARN", wt[0].line, "&wt namelists are read only when nmropt > 0", "§23.9 p.468")
    for i, s in other:
        m = re.match(r"^\s*([A-Za-z]+)\s*=\s*(\S*)", s)
        if not m:
            continue
        t = m.group(1)
        if t.upper() in man.redirect:
            if t != t.upper():
                rep.add("ERROR", i, f"redirection TYPE must be in uppercase letters: {t.upper()}={m.group(2)}", "§23.10 p.471")
            if nmropt == 0:
                rep.add("WARN", i, f"{t.upper()}= redirection with nmropt=0: restraint files are read only with nmropt > 0",
                        "§23.6.1 p.434, §23.10")
            if not m.group(2):
                rep.add("ERROR", i, f"{t.upper()}= has no file name", "§23.10 p.471")
        elif not group_lines or (i, s) not in group_lines:
            rep.add("WARN", i, f"'{s.strip()[:40]}' is not a documented redirection keyword "
                    f"({', '.join(sorted(man.redirect))})", "§23.10 p.471")
    if group_lines and not (ntr or c.num("ibelly", default=0) or c.num("idecomp", default=0)):
        i, s = group_lines[0]
        if any(re.match(r"^\s*(RES|ATOM|FIND)\b", x, re.I) for _, x in group_lines):
            # a GROUP block left in an input whose ntr was switched off: nothing in it is applied
            rep.add("WARN", i, f"GROUP input after the namelists ('{s.strip()[:40]}') is ignored: it is read only when "
                    "ntr, ibelly or idecomp is nonzero, and all three are 0 here, so none of these restraints (or belly "
                    "atoms) are applied", "§23.5 p.432, §25.2")
        else:
            rep.add("WARN", i, f"unrecognized text after the namelists ('{s.strip()[:40]}'); GROUP input is read only "
                    "when ntr, ibelly or idecomp is nonzero", "§23.5 p.432")

    # --- GaMD ---------------------------------------------------------------------------------------------
    igamd = c.num("igamd", default=0)
    if igamd > 0:
        gl = L("igamd")
        if eng in SANDER:
            rep.add("ERROR", gl, "GaMD is not available in sander (it is in pmemd, pmemd.MPI, pmemd.cuda and "
                    "pmemd.cuda.MPI)", "§26.3.6 p.527")
        if igamd in (10, 11, 14, 15, 16, 17, 18, 28) and eng and eng != "pmemd.cuda":
            rep.add("ERROR", gl, f"igamd={fv(igamd)} (LiGaMD / Pep-GaMD / PPI-GaMD / LiGaMD3) is implemented only in the "
                    "serial GPU pmemd (pmemd.cuda)", "§26.3.6 p.527")
        ntave = c.num("ntave") if c.given("ntave") else 50000.0
        if ntave <= 0:
            rep.add("ERROR", L("ntave") or gl, "GaMD needs ntave > 0 (default 50,000 for GaMD)", "§26.3.6 p.529")
        else:
            for v, d in (("ntcmdprep", 200000), ("ntcmd", 1000000), ("ntebprep", 200000), ("nteb", 1000000)):
                x = c.num(v) if c.given(v) else float(d)
                if x % ntave:
                    rep.add("ERROR", L(v) or gl, f"{v}={fv(x)} is not a multiple of ntave={fv(ntave)}: ntcmdprep, ntcmd, "
                            "ntebprep and nteb need to be multiples of ntave", "§26.3.6 p.529")
            if a.prmtop_info:
                nat = len(a.prmtop_info["masses"])
                if not (2 * nat <= ntave <= 8 * nat):
                    rep.add("NOTE", L("ntave") or gl, f"ntave={fv(ntave)}; the manual recommends about 4 times the number of "
                            f"atoms ({nat} atoms -> about {4 * nat})", "§26.3.6 p.529")
        if igamd in (10, 11, 14, 15, 16, 17, 18) and not (c.raw("timask1") or "").strip():
            rep.add("WARN", gl, f"igamd={fv(igamd)} needs timask1 (and scmask1) to select the ligand/peptide/protein",
                    "§26.3.6 p.529")
        if igamd in (16, 17, 28) and not (c.given("bgpro2atm") and c.given("edpro2atm")):
            rep.add("WARN", gl, f"igamd={fv(igamd)} needs bgpro2atm and edpro2atm", "§26.3.6 p.529")
        if c.num("irest_gamd", default=0) == 1:
            rep.add("NOTE", L("irest_gamd"), "irest_gamd=1 reads gamd-restart.dat; ntcmd and nteb are set to 0",
                    "§26.3.6 p.529")

    # --- pmemd-specific variables -------------------------------------------------------------------
    pm = {(e.get("context"), e["name"].lower()): e for e in man.E if e["program"] == "mdin (pmemd)"}
    for (nl, nm), e in pm.items():
        if c.given(nm, nl) and eng in SANDER:
            rep.add("WARN", L(nm, nl), f"{nm} is a pmemd-specific variable", cite(e))
    es, vdw, cutg = c.given("es_cutoff"), c.given("vdw_cutoff"), c.given("cut")
    if (es or vdw) and cutg:
        rep.add("WARN", L("cut"), "es_cutoff/vdw_cutoff are set: the manual says not to specify cut as well", "§24.3 p.502")
    if es and vdw and c.num("vdw_cutoff") < c.num("es_cutoff"):
        rep.add("ERROR", L("vdw_cutoff"), "vdw_cutoff must be >= es_cutoff", "§24.3 p.502")

    # --- engine limits ------------------------------------------------------------------------------------
    if eng in PMEMD:
        for nm, bad, why in (("imin", lambda v: v == 5, "trajectory analysis (imin=5)"),
                             ("nmropt", lambda v: v == 2, "nmropt=2 (NOESY, chemical shift, pseudocontact, dipolar restraints)"),
                             ("idecomp", lambda v: v != 0, "energy decomposition (idecomp != 0)"),
                             ("ipol", lambda v: v != 0, "polarizable force fields (ipol != 0)"),
                             ("igb", lambda v: v == 10, "Poisson-Boltzmann (igb=10)"),
                             ("ntmin", lambda v: v > 2, "XMIN/LMOD minimization (ntmin > 2)"),
                             ("itgtmd", lambda v: v != 0, "targeted MD (itgtmd != 0)"),
                             ("ievb", lambda v: v != 0, "EVB (ievb != 0)"),
                             ("ifqnt", lambda v: v != 0, "QM/MM (ifqnt != 0)"),
                             ("iamoeba", lambda v: v != 0, "AMOEBA (iamoeba != 0; pmemd.amoeba only)")):
            v = c.num(nm)
            if c.given(nm) and v is not None and bad(v):
                rep.add("ERROR", L(nm), f"pmemd does not support {why}; use sander", "§24.2 p.501")
        for b in blocks:
            if b.name == "&debugf":
                extra = [x.name for x in b.assigns if x.name.lower() != "do_charmm_dump_gold"]
                if extra:
                    rep.add("ERROR", b.line, f"pmemd supports only do_charmm_dump_gold in &debugf (not {', '.join(extra)})",
                            "§24.2 p.501")
        if c.given("ew_type", "&ewald") and c.num("ew_type", "&ewald") != 0:
            rep.add("ERROR", L("ew_type", "&ewald"), "pmemd supports only ew_type=0 (PME); regular Ewald needs sander",
                    "§24.2 p.502")
        if c.given("eedmeth", "&ewald") and c.num("eedmeth", "&ewald") != 1:
            rep.add("ERROR", L("eedmeth", "&ewald"), "pmemd supports only eedmeth=1", "§24.2 p.502")
        for nm in ("nbflag", "nbtell", "column_fft"):
            if c.given(nm, "&ewald"):
                rep.add("NOTE", L(nm, "&ewald"), f"pmemd ignores {nm}", "§24.2 p.502")
    if eng in GPU:
        mpi = eng.endswith(".MPI")
        if c.num("ibelly", default=0) != 0:
            rep.add("ERROR", L("ibelly"), "belly dynamics (ibelly != 0) is not supported on GPUs", "§24.6.1 p.505")
        cut = c.num("cut")
        if igb != 0 and cut is not None and c.given("cut") and cut < 9999:
            rep.add("WARN", L("cut"), f"generalized Born on GPUs does not support a cutoff shorter than the system size: "
                    f"make sure cut={cut:g} exceeds the largest distance in the system (the default with igb > 0 is "
                    "9999.0)", "§24.6.1 p.505, §23.7.1 p.459")
        if nmropt > 1:
            rep.add("ERROR", L("nmropt"), "nmropt > 1 is not supported on GPUs", "§24.6.1 p.505")
        elif nmropt == 1:
            types = {(x.raw or "").strip("'\" ").upper() for b in blocks if b.name == "&wt" for x in b.assigns
                     if x.name.lower() == "type"}
            other_t = sorted(types - {"TEMP0", "TEMP0LES", "TAUTP", "END", "DUMPFREQ", "REST"})
            if other_t or not types:
                rep.add("NOTE", L("nmropt"), "nmropt=1 on GPUs: only changes that keep the force-field parameters are "
                        "supported (umbrella restraints, Jarzynski, TEMP0 ramps; varying VDW parameters is not)"
                        + (f"; check &wt type {', '.join(other_t)}" if other_t else ""), "§24.6.1 p.505")
        if c.num("nrespa", default=1) != 1:
            rep.add("ERROR", L("nrespa"), "multiple time stepping (nrespa != 1) is not supported on GPUs", "§24.6.1 p.506, §24.5 p.504")
        if imin == 1 and mpi:
            rep.add("ERROR", L("imin"), "minimization on GPUs runs only on a single GPU (pmemd.cuda, not .MPI)", "§24.6.1 p.506")
        if es and vdw and c.num("es_cutoff") != c.num("vdw_cutoff"):
            rep.add("ERROR", L("es_cutoff"), "different es_cutoff and vdw_cutoff are not supported on GPUs", "§24.6.1 p.506")
        if c.given("order", "&ewald") and c.num("order", "&ewald") > 4:
            rep.add("ERROR", L("order", "&ewald"), "PME interpolation order > 4 is not supported on GPUs", "§24.6.1 p.506")
        if c.num("iemap", default=0) > 0:
            rep.add("ERROR", L("iemap"), "EMAP restraints (iemap > 0) are not supported on GPUs", "§24.6.1 p.506")
        if c.given("vlimit") and (c.num("vlimit") or 0) > 0:
            rep.add("ERROR", L("vlimit"), "vlimit is not supported on GPUs (their default is -1)", "§24.6.1 p.506, §23.6.7 p.440")
        for nm in ("ntpr", "ntwx", "ntwv", "ntwe"):
            v = c.num(nm) if c.given(nm) else None
            if v is not None and 0 < v < 100:
                rep.add("NOTE", L(nm), f"{nm}={fv(v)}: on GPUs avoid values below 100 (except 0); 1000 or more is better "
                        "for performance", "§24.6.6 p.509")
        if c.given("ntave") and c.num("ntave") != 0 and igamd == 0:
            rep.add("NOTE", L("ntave"), "ntave != 0 makes the GPU code compute energies every step (20% or more slower)",
                    "§24.6.6 p.510")
        if ntr == 1 and c.num("netfrc", "&ewald", default=1) != 0:
            pass  # already noted above
        # box >= 3 x cutoff in every direction
        if a.box and igb == 0 and (ntb is None or ntb != 0):
            # cut defaults to 8.0 when igb=0 (23.7.1 p.459); pmemd's es_cutoff/vdw_cutoff replace it (24.3)
            if es or vdw:
                cutoff, cname = max(c.num("es_cutoff") or 0, c.num("vdw_cutoff") or 0), "es_cutoff/vdw_cutoff"
            elif c.given("cut"):
                cutoff, cname = c.num("cut"), f"cut={c.num('cut'):g}"
            else:
                cutoff, cname = 8.0, "cut=8.0, its default when igb=0 (§23.7.1 p.459)"
            w = box_widths(*a.box)
            where = L("es_cutoff") or L("vdw_cutoff") or L("cut")
            if min(w) < 3 * cutoff:
                rep.add("ERROR", where, f"smallest box width {min(w):.2f} A (from {a.box_src}) is less than 3 x the "
                        f"nonbonded cutoff ({cname}: {3 * cutoff:g} A); the GPU code traps this", "§24.6 p.505")
            elif min(w) < 3 * cutoff * 1.05:
                rep.add("WARN", where, f"smallest box width {min(w):.2f} A (from {a.box_src}) is within 5% of 3 x the "
                        f"nonbonded cutoff ({cname}: {3 * cutoff:g} A); the manual warns that the pair list may become "
                        "invalid if the box shrinks too much, as in systems not yet pressure-equilibrated", "§24.6 p.505")
    if a.box and not eng:
        rep.add("NOTE", None, "a box was given but no --engine: the GPU box-size rule is checked only with "
                "--engine pmemd.cuda[.MPI]")


# ----------------------------------------------------------------------------------------------
# MMPBSA.py input (40.3.1)
# ----------------------------------------------------------------------------------------------
def check_mmpbsa(rep, man, blocks, inline_hash):
    for i in inline_hash:
        rep.add("ERROR", i, "in-line '#' comment: MMPBSA.py allows comments only on lines that start with '#' "
                "(an in-line comment is an input error)", "§40.3.1 p.960")
    for b in blocks:
        for x in b.assigns[:-1]:
            if not x.comma:
                rep.add("ERROR", x.line, f"no comma after {x.name}={x.raw[:30]}: MMPBSA.py variable declarations must be "
                        "comma-delimited", "§40.3.1 p.953, p.960")
    c = Cntrl(man, blocks)
    names = {b.name for b in blocks}
    if "&decomp" in names and not c.given("idecomp", "&decomp"):
        e = (man.entries("mmpbsa", "&decomp", "idecomp") or [None])[0]
        rep.add("ERROR", next(b.line for b in blocks if b.name == "&decomp"),
                "&decomp without idecomp: the manual says idecomp has no default and must be specified", cite(e))
    if "&general" not in names:
        rep.add("NOTE", None, "no &general namelist: frame selection and other general settings take their defaults",
                "§40.3.1 p.953")


# ----------------------------------------------------------------------------------------------
# command scripts
# ----------------------------------------------------------------------------------------------
def check_commands(rep, man, text, prog):
    """Command names in a cpptraj or tleap script. cpptraj: '#' anywhere starts a comment and a line ending
    in '\\' continues on the next (38.2.2 p.728); 'done' ends a 'for' loop (38.4.1 p.734); "X = expr" is data
    set math (38.5.2 p.737).
    tleap: '#' starts a comment; lines inside a multi-line { ... } list are data, not commands."""
    cmds = man.commands[prog]
    depth = 0
    cont = False
    for i, raw in enumerate(text.split("\n"), 1):
        masked, _ = mask_quotes(raw)
        s_ = raw[:masked.index("#")] if "#" in masked else raw
        if prog == "cpptraj":
            was_cont, cont = cont, s_.rstrip().endswith("\\")
            s_ = s_.strip()
            if was_cont or not s_:
                continue  # blank, comment, or the continuation of the previous command
            word = s_.split()[0]
            if word.startswith("$") or word == "done" or re.match(r"^[^\s=]+\s*=", s_):
                continue  # script variable, end of a 'for' loop, data set math "X = Y - 10" (38.5.2 p.737)
        else:
            s_ = s_.strip()
            start_depth = depth
            depth = max(0, depth + masked.count("{") - masked.count("}"))
            if not s_ or start_depth > 0 or s_[0] in "{}":
                continue
            m = re.match(r"^([A-Za-z_][\w.]*)\s*=\s*(.*)$", s_)
            if m:  # x = loadPdb file.pdb / x = { ... } / x = 3.0 / WAT = OPC (a unit, 3.7 p.56)
                rhs = m.group(2).strip()
                if not rhs or not rhs[0].isalpha() or len(rhs.split()) == 1:
                    continue
                word = rhs.split()[0]
            else:
                word = s_.split()[0]
        if word.lower() not in cmds:
            close = difflib.get_close_matches(word.lower(), list(cmds), n=3, cutoff=0.75)
            best = max((difflib.SequenceMatcher(None, word.lower(), c).ratio() for c in close), default=0)
            if best >= 0.85:  # one or two characters off a documented command: a typo
                rep.add("ERROR", i, f"'{word}' is not a documented {prog} command; did you mean: {', '.join(close)}?")
            else:  # the program may still accept it (e.g. tleap 'charge'), but the manual does not document it
                rep.add("WARN", i, f"'{word}' is not documented as a {prog} command in the Amber26 manual" +
                        (f" (close: {', '.join(close)})" if close else "") + "; check it before relying on it")


# ----------------------------------------------------------------------------------------------
def best_family(man, blocks):
    """The program (or family) whose documented namelists, then variables, best match the file's.
    Several programs use &cntrl (sander/pmemd, py_resp, gbnsr6, pbsa); the variables decide."""
    best = None
    for fam, nls in man.nl.items():
        n_nl = sum(1 for b in blocks if b.name in nls)
        if not n_nl:
            continue
        n_var = sum(1 for b in blocks if b.name in nls for x in b.assigns if x.name.lower() in nls[b.name])
        score = (n_nl, n_var, fam == "mdin", fam)
        best = max(best, score) if best else score
    return best[3] if best else None


def detect_kind(text, blocks, man):
    if blocks:
        fam = best_family(man, blocks)
        if fam == "mdin" and {b.name for b in blocks} == {"&colvar"}:
            # an NFE collective-variable file: "the colvar namelist in a separate file" (27.5.2 p.607), read
            # through cv_file; it has no title line and no &cntrl of its own
            return "namelist"
        if fam in ("mdin", "mmpbsa", "disang"):
            return fam
        return "namelist"
    words = []
    for ln in text.split("\n"):
        s_ = ln.split("#")[0].strip()
        if s_:
            m = re.match(r"^[A-Za-z_]\w*\s*=\s*([A-Za-z]\w*)\s+\S", s_)  # tleap "x = loadPdb a.pdb"
            words.append((m.group(1) if m else s_.split()[0]).lower())
    tl = sum(w in man.commands["tleap"] for w in words)
    ct = sum(w in man.commands["cpptraj"] for w in words)
    if tl == ct == 0:
        return "unknown"
    return "tleap" if tl > ct else "cpptraj"


def check_column_one(rep, text, blocks):
    """sander/pmemd: "the first character on each line of a namelist block must be a blank" (23.6 p.432)."""
    raw = text.split("\n")
    bad = []
    for b in blocks:
        last = max((ln for _, ln in b.lines), default=b.line)
        for i in range(b.line, last + 1):
            ln = raw[i - 1] if i - 1 < len(raw) else ""
            if ln and not ln[0].isspace() and strip_comment(ln).strip():
                bad.append(i)
    if bad:
        shown = ", ".join(map(str, bad[:8])) + (" ..." if len(bad) > 8 else "")
        rep.add("NOTE", bad[0], f"namelist line(s) start in column 1 (lines {shown}); the manual says the first "
                "character on each line of a namelist block must be a blank, although many of its own sample "
                "inputs start in column 1", "§23.6 p.432")


def check_file(path, man, a):
    text = open(path, encoding="utf-8", errors="replace").read()
    rep = Report(str(path))
    title, blocks, other, _ = parse_namelist_file(text)
    kind = a.kind or detect_kind(text, blocks, man)
    if kind == "mmpbsa":
        title, blocks, other, inline_hash = parse_namelist_file(text, "mmpbsa")
    if kind in ("mdin", "mmpbsa", "disang"):
        fam = kind
        label = {"mdin": "sander/pmemd input", "mmpbsa": "MMPBSA.py input", "disang": "NMR restraint files"}[kind]
        check_namelists(rep, man, fam, blocks, label)
        if kind == "mdin":
            check_mdin(rep, man, title, blocks, other, a)
            check_column_one(rep, text, blocks)
        elif kind == "mmpbsa":
            check_mmpbsa(rep, man, blocks, inline_hash)
    elif kind == "namelist":
        fam = best_family(man, blocks)
        if fam is None:
            rep.add("ERROR", None, "none of these namelists is documented in the manual: " +
                    ", ".join(b.name for b in blocks))
        else:
            rep.add("NOTE", None, f"checked against the namelists documented for: {fam} (best match for the "
                    "namelists and variables in this file)")
            check_namelists(rep, man, fam, blocks, fam)
    elif kind in ("cpptraj", "tleap"):
        check_commands(rep, man, text, kind)
    else:
        rep.add("ERROR", None, "cannot tell what kind of input this is; use --kind")
    rep.kind = kind
    return rep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--kind", choices=["mdin", "mmpbsa", "disang", "namelist", "cpptraj", "tleap"])
    ap.add_argument("--engine", choices=sorted(SANDER | PMEMD),
                    help="executable that will run the mdin; enables pmemd (24.2) and GPU (24.6) checks")
    ap.add_argument("--prmtop", help="Amber topology: hydrogen masses (HMR) and atom count")
    ap.add_argument("--inpcrd", help="starting coordinates (ASCII or NetCDF restart): box for the GPU size check")
    ap.add_argument("--box", help="a,b,c[,alpha,beta,gamma] (Angstrom, degrees); overrides --inpcrd and --prmtop")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    man = Manual()
    box_arg = a.box
    a.prmtop_info, a.box, a.box_src = None, None, None
    if a.prmtop:
        a.prmtop_info = read_prmtop(a.prmtop)
        if a.prmtop_info.get("box"):
            b = a.prmtop_info["box"]  # BOX_DIMENSIONS: beta, a, b, c (the prmtop stores one angle)
            ang = b[0] if abs(b[0] - 109.4712206) < 1e-3 else 90.0  # truncated octahedron: all three 109.47
            a.box, a.box_src = [b[1], b[2], b[3], ang, b[0], ang], f"{a.prmtop} BOX_DIMENSIONS (box as built)"
    if a.inpcrd:
        try:
            a.box, a.box_src = read_box(a.inpcrd), a.inpcrd
        except (ValueError, OSError) as ex:
            ap.error(f"--inpcrd {a.inpcrd}: {ex}")
    if box_arg:
        try:
            a.box = [float(x) for x in box_arg.replace(" ", "").split(",")]
        except ValueError:
            a.box = []
        if len(a.box) == 3:
            a.box += [90.0, 90.0, 90.0]
        if len(a.box) != 6:
            ap.error("--box takes a,b,c or a,b,c,alpha,beta,gamma")
        a.box_src = "--box"
    reps = [check_file(f, man, a) for f in a.files]
    if a.json:
        print(json.dumps([{"file": r.path, "kind": r.kind, "findings": r.items} for r in reps], indent=1))
    else:
        print("\n\n".join(f"{r.text()}" for r in reps))
    return 1 if any(r.errors for r in reps) else 0


if __name__ == "__main__":
    sys.exit(main())
