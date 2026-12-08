#!/usr/bin/env python3
"""Look up Amber26 variables, options and commands in references/flags.json.

Every entry comes from the Amber 2026 Reference Manual and points to the reference file, section and
PDF page where it is documented. A name the manual documents in several places has one entry per place.

Examples:
  lookup.py ntt                        every entry named ntt (all programs)
  lookup.py ntt -c '&cntrl'            only the &cntrl one
  lookup.py cpptraj:rms                program:name shorthand
  lookup.py -s "monte carlo barostat"  search names, descriptions and value texts
  lookup.py --list -c '&ewald'         every name documented for a namelist or context
  lookup.py --list -p pmemd            every name documented for a program
  lookup.py --programs                 programs, with their contexts and entry counts
  lookup.py igamd --json               the raw entries
"""
import argparse
import difflib
import json
import re
import sys
import textwrap
from collections import Counter, defaultdict
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
REF = SKILL / "references"
PAGE_RE = re.compile(r"^<!-- page (\d+) -->")


def load():
    if not (REF / "flags.json").is_file():
        sys.exit("references/flags.json not found: build the references first with python3 tools/build_references.py /path/to/Amber26.pdf (see README.md).")
    with open(REF / "flags.json", encoding="utf-8") as fh:
        return json.load(fh)["entries"]


def names_of(e):
    out = [e["name"]] + list(e.get("aliases") or [])
    if e.get("printed_as"):
        out.append(e["printed_as"])
    return out


def norm(s):
    return s.lower().lstrip("-").strip()


_lines_cache = {}


def locate(e):
    """Line of the entry in its reference file. Within the entry's PDF page (and up to 40 lines before
    its page marker, where an entry can begin), prefer the section heading that names it, then a line
    that defines it (a list item, bold or code name at the start of a line, or a syntax line), then the
    first line that names it."""
    f = e.get("file")
    if not f or not (REF / f).exists():
        return None
    if f not in _lines_cache:
        text_lines = (REF / f).read_text(encoding="utf-8").split("\n")
        fence, in_code = False, []
        for ln in text_lines:
            if ln.strip().startswith("```"):
                fence = not fence
                in_code.append(False)
            else:
                in_code.append(fence)
        _lines_cache[f] = (text_lines, in_code)
    lines, in_code = _lines_cache[f]
    page, start = e.get("page"), 0
    if page:
        for i, ln in enumerate(lines):
            m = PAGE_RE.match(ln.strip())
            if m and int(m.group(1)) == page:
                start = i
                break
    pats = [re.escape(n) for n in names_of(e) if n]
    if not pats:
        return start + 1 if page else None
    alt = "(?:" + "|".join(pats) + ")"
    rx = re.compile(r"(?<![\w-])" + alt + r"(?![\w])")
    head = re.compile(r"^#+\s.*(?<![\w-])" + alt + r"(?![\w])")
    marked = re.compile(r"^\s*(?:(?:[-*]\s+)(?:\*\*|`)?\[?|(?:\*\*|`)\[?)" + alt + r"(?:\*\*|`|\]|:|\s|$)")
    plain = re.compile(r"^(\s*)" + alt + r"(?:\s|:|=|$)")

    def defn(i):  # list item / bold / code name at line start; a bare name only in code or indented help
        ln = lines[i]
        if marked.search(ln):
            return True
        m = plain.search(ln)
        return bool(m) and (in_code[i] or bool(m.group(1)) or ln.lstrip().startswith("-"))
    lo = max(0, start - 40)  # an entry can begin just before the page marker of its page
    end = len(lines)
    if page:
        for i in range(start + 1, len(lines)):
            if PAGE_RE.match(lines[i].strip()):
                end = i
                break
    near = list(range(start, end)) + list(range(lo, start))
    sec = str(e.get("section") or "")

    def own_heading(ln):  # a heading that names the entry and belongs to its section
        m = re.match(r"#+\s+([\d.]+)", ln)
        return head.search(ln) and (not sec or not m or m.group(1).rstrip(".").startswith(sec))

    for i in near:
        if own_heading(lines[i]):
            return i + 1
    for i in near:
        if defn(i):
            return i + 1
    for i in list(range(start, min(len(lines), start + 400))) + list(range(lo, start)):
        if rx.search(lines[i]):
            return i + 1
    return start + 1 if page else None


def where(e):
    ln = locate(e)
    loc = f"references/{e['file']}" + (f":{ln}" if ln else "") if e.get("file") else "references/?"
    sec = f"§{e['section']}" if e.get("section") else ""
    pg = f"p.{e['page']}" if e.get("page") else ""
    return " ".join(x for x in (sec, pg, loc) if x)


def fmt(e, full=False, width=100):
    w = lambda t, ind="    ": textwrap.fill(t, width=width, initial_indent=ind, subsequent_indent=ind)
    ctx = e.get("context") or ""
    head = f"{e['name']}  [{e['program']}{' ' + ctx if ctx else ''}]  {e['kind']}"
    if e.get("common"):
        head += "  (common option)"
    out = [head, "    " + where(e)]
    if e.get("aliases"):
        out.append("    aliases: " + ", ".join(e["aliases"]))
    if e.get("printed_as"):
        out.append(f"    printed as: {e['printed_as']}")
    if e.get("syntax"):
        syn = e["syntax"] if full else e["syntax"].split("\n")[0] + (" ..." if "\n" in e["syntax"] else "")
        out.append("    syntax: " + syn.replace("\n", "\n            "))
    d = (e.get("description") or "").strip()
    if d:
        out.append(w(d if full or len(d) <= 600 else d[:600] + " [...]"))
    if e.get("default") is not None:
        src = e.get("default_source")
        out.append(f"    default: {e['default']}" + (" (depends on other settings)" if e.get("default_conditional") else "")
                   + (f'  <- "{src[:160]}"' if src and full else ""))
    elif re.search(r"(?i)\bno default", e.get("default_source") or ""):
        out.append(f'    default: none  <- "{e["default_source"][:160]}"')
    if e.get("units"):
        out.append("    units: " + ", ".join(e["units"]))
    vals = e.get("values") or []
    if vals:
        out.append("    values:")
        for v in vals if full or len(vals) <= 20 else vals[:20]:
            vd = (v.get("description") or "").strip()
            vd = vd if full or len(vd) <= 160 else vd[:160] + " [...]"
            says = re.search(r"\(default\b|\bdefault\)|^\W*default\b|\[default", vd, re.I)
            mark = " (default)" if v.get("is_default") and not says else ""
            out.append(w(f"{v['value']}{mark}: {vd}", "      ").rstrip())
        if not full and len(vals) > 20:
            out.append(f"      ... {len(vals) - 20} more (use --full)")
    if e.get("args") and full:
        out.append("    arguments:")
        for a in e["args"]:
            out.append(w(f"{a.get('arg')}: {a.get('description', '')}", "      "))
    elif e.get("args"):
        out.append(f"    arguments: {len(e['args'])} documented (use --full)")
    if e.get("usage"):
        out.append("    usage: " + e["usage"][:300])
    if e.get("note"):
        out.append(w("NOTE: " + e["note"]))
    if e.get("source") and e["source"] not in ("option list",):
        out.append(f"    evidence: {e['source']}")
    if e.get("see_also"):
        out.append("    also documented as: " + ", ".join(e["see_also"]))
    return "\n".join(out)


def filt(E, a):
    out = E
    if a.program:
        p = a.program.lower()
        base = p.split(".")[0]  # pmemd.cuda, pmemd.MPI, sander.MPI ...
        if base in ("sander", "pmemd"):  # both read the mdin namelists, documented under "mdin"
            out = [e for e in out if base in e["program"].lower() or e["program"].lower() == "mdin"]
        else:
            out = [e for e in out if p == e["program"].lower()] or [e for e in out if p in e["program"].lower()]
    if a.context:
        c = a.context.lower()
        out = [e for e in out if c == (e.get("context") or "").lower()] or \
              [e for e in out if c in (e.get("context") or "").lower()]
    if a.kind:
        out = [e for e in out if e["kind"] == a.kind]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("term", nargs="*", help="name(s) to look up; program:name narrows the program")
    ap.add_argument("-p", "--program", help="program (exact, else substring): mdin, cpptraj, tleap, pmemd, parmed, ...")
    ap.add_argument("-c", "--context", help="namelist or context: '&cntrl', '&ewald', action, 'LEaP command', ...")
    ap.add_argument("-k", "--kind", choices=["namelist_variable", "keyword", "command", "cli_option", "file", "api_field"])
    ap.add_argument("-s", "--search", action="store_true", help="treat the terms as words to search for")
    ap.add_argument("--list", action="store_true", help="list names (use with -p/-c/-k)")
    ap.add_argument("--programs", action="store_true", help="list programs and contexts")
    ap.add_argument("--full", action="store_true", help="print every value, argument and the whole description")
    ap.add_argument("--json", action="store_true", help="print the matching entries as JSON")
    a = ap.parse_args()
    E = load()

    if a.programs:
        by = defaultdict(Counter)
        for e in E:
            by[e["program"]][e.get("context") or "-"] += 1
        for p in sorted(by, key=str.lower):
            ctxs = ", ".join(f"{c} ({n})" for c, n in by[p].most_common())
            print(f"{p}: {sum(by[p].values())} entries; {ctxs}")
        return 0

    if a.list:
        sel = filt(E, a)
        if not sel:
            print("no entries for that program/context/kind", file=sys.stderr)
            return 1
        groups = defaultdict(list)
        for e in sel:
            groups[(e["program"], e.get("context") or "")].append(e)
        for (p, c), es in sorted(groups.items(), key=lambda kv: (kv[0][0].lower(), kv[0][1].lower())):
            seen = []
            for e in es:
                if e["name"] not in seen:
                    seen.append(e["name"])
            print(f"{p} {c} ({len(seen)}):")
            print(textwrap.fill(", ".join(seen), width=100, initial_indent="  ", subsequent_indent="  "))
        return 0

    if not a.term:
        ap.print_help()
        return 2

    if a.search:
        words = [w.lower() for w in a.term]
        hits = []
        for e in filt(E, a):
            blob = " ".join([*names_of(e), e.get("description") or "", e.get("syntax") or "", e.get("note") or "",
                             *[(v.get("description") or "") + " " + str(v["value"]) for v in e.get("values") or []]]).lower()
            if all(w in blob for w in words):
                score = sum(3 for w in words if any(w in n.lower() for n in names_of(e))) + \
                    sum(1 for w in words if w in (e.get("description") or "").lower()[:200])
                hits.append((-score, e["program"], e["name"], e))
        hits.sort(key=lambda h: h[:3])
        if a.json:
            print(json.dumps([h[3] for h in hits], indent=1, ensure_ascii=False))
            return 0 if hits else 1
        for _, _, _, e in hits[:60]:
            d = re.sub(r"\s+", " ", e.get("description") or "")[:110]
            print(f"{e['name']}  [{e['program']} {e.get('context') or ''}]  {where(e)}\n    {d}")
        if len(hits) > 60:
            print(f"... {len(hits) - 60} more; narrow with -p/-c/-k or more words")
        if not hits:
            print("no match", file=sys.stderr)
        return 0 if hits else 1

    rc = 0
    allnames = sorted({n for e in E for n in names_of(e)})
    for term in a.term:
        prog = None
        if ":" in term and not term.startswith(":"):
            prog, term = term.split(":", 1)
        args = argparse.Namespace(**{**vars(a), "program": prog or a.program})
        pool = filt(E, args)
        hits = [e for e in pool if any(n.lower() == term.lower() for n in names_of(e))]
        if not hits:
            hits = [e for e in pool if any(norm(n) == norm(term) for n in names_of(e))]
        if a.json:
            print(json.dumps(hits, indent=1, ensure_ascii=False))
        elif hits:
            print(f"### {term}: {len(hits)} entr{'y' if len(hits) == 1 else 'ies'}\n")
            print("\n\n".join(fmt(e, a.full) for e in hits) + "\n")
        if not hits:
            rc = 1
            elsewhere = [e for e in E if any(n.lower() == term.lower() for n in names_of(e))]
            if elsewhere and (prog or a.program or a.context or a.kind):
                where_ = "; ".join(f"{e['program']} [{e.get('context') or e['kind']}] {where(e)}" for e in elsewhere[:6])
                print(f"'{term}' is not documented for that program/context/kind; it is documented for: {where_}"
                      + (f" (+{len(elsewhere) - 6} more)" if len(elsewhere) > 6 else ""), file=sys.stderr)
                continue
            close = difflib.get_close_matches(term, allnames, n=8, cutoff=0.75)
            msg = f"'{term}' is not a documented name" + (f" for that program/context" if (prog or a.program or a.context) else "")
            print(msg + (". Close names: " + ", ".join(close) if close else ". Try -s to search descriptions."),
                  file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())
