#!/usr/bin/env python3
"""Build references/flags.json from the converted reference files.

Every documented input variable, keyword, command and command-line option becomes one entry,
with the manual's own description, default, allowed values and units copied verbatim
(defaults/units are extracted from the description text; "default_source" keeps the exact
sentence so a reader can verify it). Nothing is inferred beyond what the text says.

Sources inside references/*.md:
  1. flag lists      "- **name**: description" / "- `name`: description" (+ nested "= value" items)
  2. paragraph flags "`name` description" and tables "| name | description |"
  3. command headings  "### 38.12.70. rms | rmsd" followed by a syntax code block (cpptraj, LEaP, ...)
  4. usage/help code blocks with "-x" / "--long" option lines (antechamber, parmchk2, pdb4amber, ...)
  5. documentation code blocks "name = text" / "= value text" (py_resp.py and pype-resp.py inputs;
     sections with codeblock_vars in tools/flag_context.yaml)
  6. tools/flags_supplement.yaml: variables the manual defines only in running text (description =
     regex match in the reference file, so still verbatim), errata for misprinted flag names, and
     prose scans (CMake -D variables named in running text and build examples).

Program and namelist come from tools/flag_context.yaml (section -> program/context), refined by
namelist names (&cntrl, &ewald, ...) in headings, run-in headings and sentences of the section,
and by the manual's own sample inputs in the same section.

A variable documented in several places gets one entry per place. "key" (program.context.name) is
shared; "id" is unique: the primary entry (most complete; sander/pmemd chapters 23-24 preferred for
mdin) has id == key, the others key@section.

Usage: build_flags.py REF_DIR CONTEXT_YAML OUT_JSON [SUPPLEMENT_YAML]
"""
import json
import re
import sys
from pathlib import Path

import yaml

TERM_RE = re.compile(r"^(\s*)- (\*\*|`)(.+?)(\*\*|`)(:?)\s?(.*)$")
VALUE_RE = re.compile(r"^\s*(=|<|>|≤|≥|!=)\s*(.*)$")
HEAD_RE = re.compile(r"^(#{2,4}) (\d+(?:\.\d+)+)\.? (.*)$")
NAMELIST_RE = re.compile(r"&([a-z_][a-z0-9_]*)\b", re.I)
VALUE_TOKEN = (r"(?:[-−+]?(?:\d{1,3}(?:,\d{3})+(?![\d.])|\d+\.\d+|\d+|\.\d+)(?!\d|\.\d)(?:[eEdD][-−+]?\s?\d+)?(?:\s*[x×]\s*10\s*[-−]?\d+)?(?:[-−]\d+)?"  # 0.001, 1.0e-5, 10−5
               r"(?:\s?(?:Å|ps|fs|ns|K|mM|M|bar|atm|kcal/mol|degrees|steps|debye|Debye)(?![\w]))?"
               r"|['’‘\"“][^'’\"”]{0,40}['’\"”]"                                                    # quoted strings
               r"|an? empty string|empty|none|None|NONE|true|false|True|False|yes|no|on|off"
               r"|[A-Za-z_][\w.\-]*(?=[.,;)]|\s|$))")
DEFAULT_PATTERNS = [
    r"(" + VALUE_TOKEN + r")\s*\((?:the\s+)?default for\b",                                    # vlimit: "20 (the default for CPU codes ...)"
    r"[Dd]efault\s*[:=]?\s*[A-Za-z_]\w*\s*=\s*(" + VALUE_TOKEN + r")",                     # (Default: basis = 'SZ')
    r"\(\s*[Dd]efault(?:\s+is)?\s*[:=]?\s*(" + VALUE_TOKEN + r")\s*\)",            # (Default = 0)  (default: 1)
    r"\b[Dd]efault(?: value)?(?: is| =|:| of| value is)\s+(?:set to\s+)?(" + VALUE_TOKEN + r")(?=[\s.,;)\]]|$)",
    r"\b[Dd]efault\s+([-−+]?(?:\d{1,3}(?:,\d{3})+(?![\d.])|\d+\.\d+|\d+|\.\d+)(?:[eE][-−+]?\d+)?(?:\s?(?:Å|ps|fs|ns|K|kcal/mol))?)(?=[\s.,;)]|$)",
    r"\bdefaults? to\s+(" + VALUE_TOKEN + r")(?=[\s.,;)\]]|$)",
    r"\b[Tt]he default (?:value )?(?:is|=|of)\s+(?:set to\s+)?(" + VALUE_TOKEN + r")(?=[\s.,;)\]]|$)",
    r"(?:=|set to|is|value of|of)\s*([-−]?\d[\d.]*)\s*,?\s*\((?:the\s+)?default\)",      # "If netfrc = 1, (the default)", "a value of 44.6 (default)"
]
STOPWORD_VALUES = {"is", "the", "for", "a", "an", "to", "of", "in", "when", "if", "it", "this", "that", "be", "value",
                   "values", "setting", "behavior", "behaviour", "and", "or", "with", "on", "are", "not", "generally",
                   "will", "which", "used", "use", "by", "as", "at", "chosen"}
UNIT_RE = re.compile(
    r"\((?:in |unit[s]?:?\s*)?(ps|fs|ns|psec|Å|Angstroms?|kcal/mol(?:/Å2?)?|kcal·mol−1(?:\s*·Å\s*−[12])?|K|bars?|atm|"
    r"degrees?|radians?|ps−1|Å−1|e|a\.u\.|g/cm3|mol/L|M)\)|\bin (ps|fs|ps−1|Å|Angstroms?|kcal/mol|bar|K|degrees)\b")
WORD_DEFAULT_OK = {"none", "true", "false", "yes", "no", "on", "off", "stdin", "stdout", "empty", "an empty string",
                   "a empty string"}
# Words the PDF sometimes typesets like flag names ("Example", "Usage", "Limitations", ...)
JUNK_NAMES = {"example", "examples", "usage", "for", "the", "limitations", "note", "notes", "options", "synopsis",
              "name", "description", "default", "see", "if", "when", "this", "these", "where", "input", "output",
              "required", "optional", "returns", "parameters", "arguments", "warning", "read", "write"}
FILE_WORDS = {"mdin", "mdout", "prmtop", "inpcrd", "pqr", "restrt", "mdcrd", "refc", "mdinfo", "mdvel", "mden",
              "inptraj", "parm7", "rst7"}
LIST_INTRO = re.compile(r"(?:\b(?:are|is|include|includes|following|options|values|be|either)\s*:?|:)\s*$")
IDENT_RE = re.compile(r"^[A-Za-z_][\w.\-()]*$")
# command-line help blocks: "-o FILE, --output FILE   text", "--crd0=CRD0  text", "-nef <filename>: text", "-help (text)"
OPT_TOKEN = r"-{1,2}[A-Za-z][\w\-]*"
META_STRICT = r"(?:<[^<>]*>|\[[^\[\]]*(?:\[[^\[\]]*\][^\[\]]*)*\]|\{[^{}]*\}|[A-Z_][A-Z0-9_\-]*)"
META_LOOSE = r"(?:" + META_STRICT + r"|[A-Za-z_][\w\-.]*)"
LABEL_STRICT = OPT_TOKEN + r"(?:(?:, ?| |=)(?:" + OPT_TOKEN + r"|" + META_STRICT + r"))*"
LABEL_LOOSE = OPT_TOKEN + r"(?:(?:, ?| |=)(?:" + OPT_TOKEN + r"|" + META_LOOSE + r"))*"
OPT_LINE_RE = re.compile(r"^(\s{0,12})(" + LABEL_LOOSE + r")(\s{2,})(\S.*)$")
OPT_STRICT_SEP_RE = re.compile(r"^(\s{0,12})(" + LABEL_STRICT + r")(:\s+|\s+(?=\())(\S.*)$")
OPT_ONLY_RE = re.compile(r"^\s{0,12}(" + LABEL_STRICT + r"),?\s*$")
OPT_ONE_SPACE_RE = re.compile(r"^(\s{0,12})(" + OPT_TOKEN + r") (\S.*)$")
USAGE_RE = re.compile(r"(?i)\busage:\s*\*?([A-Za-z_][\w.\-]*)")
PAGE_LINE_RE = re.compile(r"<!-- page (\d+) -->")
CODE_CONT = "<!-- code block continues -->"  # written by convert_manual.py where a code block crosses a page
JOIN = "\x00join"


def join_split_fences(lines):
    """A code block that crosses a PDF page break is split by the converter:
        ```  /  (blank)  /  <!-- page N -->  /  <!-- code block continues -->  /  ```
    Give back the lines with the two fences, the blank line and CODE_CONT replaced by JOIN, keeping the
    page marker, so that the block reads as one. Line numbers do not change."""
    out = list(lines)
    for i, ln in enumerate(lines):
        if ln.strip() != CODE_CONT:
            continue
        k = i - 1
        while k >= 0 and (not lines[k].strip() or PAGE_LINE_RE.fullmatch(lines[k].strip())):
            k -= 1
        j = i + 1
        if k >= 0 and j < len(lines) and lines[k].strip() == "```" and lines[j].strip() == "```":
            for x in range(k, j + 1):
                if not PAGE_LINE_RE.fullmatch(lines[x].strip()):
                    out[x] = JOIN
    return out


def clean(s):
    s = re.sub(r"\*\*|`", "", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)([^*]+?)\*(?![A-Za-z_*])", r"\1", s)  # "*r*1" (italic + subscript) -> "r1"
    return re.sub(r"\s+", " ", s).strip()


def find_default(desc, name=None):
    """Return (value, sentence). value is None when the text mentions a default we cannot pin to a token."""
    if name and re.fullmatch(r"[A-Za-z_]\w*", name):
        for sm in re.finditer(r"(?:[^.]|\.(?=\d))*\bdefault(?:[^.]|\.(?=\d))*", desc, re.I):  # "(Default: debug = 0)" -> 0; keeps "5.9864"
            found = re.findall(r"\b" + re.escape(name) + r"\s*=\s*(" + VALUE_TOKEN + r")", sm.group(0))
            vals = list(dict.fromkeys(re.sub(r"(?<=[eEdD][-+])\s(?=\d)", "", v.strip().rstrip(".").replace("−", "-"))
                                      for v in found))  # "1.0E- 08" (broken at a line end in the PDF)
            if len(vals) > 1:  # "ntb=0 when igb > 0, ntb=2 when ntp > 0, and ntb=1 otherwise"
                return None, sm.group(0).strip()
            if vals:
                return vals[0], sm.group(0).strip()
    for pat in DEFAULT_PATTERNS:
        m = re.search(pat, desc)
        if m:
            val = m.group(1).strip().rstrip(".").strip()
            if val.lower() in STOPWORD_VALUES or not val:
                continue
            if re.fullmatch(r"[-−]?\d{1,3}(?:,\d{3})+", val):  # "200,000" -> 200000
                val = val.replace(",", "")
            if re.fullmatch(r"[-−+]?[\d.]+[eEdD][-−+]?\s\d+", val):  # "1.0E- 6" (broken at a line end in the PDF)
                val = re.sub(r"\s", "", val)
            start = 0
            for sp in re.finditer(r"(?<!\d)\.\s", desc[:m.start()]):  # sentence start; not "44.6"
                start = sp.end()
            end = desc.find(". ", m.end())
            return val.replace("−", "-"), desc[start: end + 1 if end > 0 else len(desc)].strip()
    m = re.search(r"[^.]*\bdefault\b[^.]*\.?", desc, re.I)
    if m:
        return None, m.group(0).strip()
    return None, None


def is_default_text(d):
    return bool(re.search(r"\((?:the\s+)?default\)|^\(default\b|\bdefault\)?\.?$|^default\b|\(default[;,:]", d.strip(), re.I))


def find_units(desc):
    out = []
    for m in UNIT_RE.finditer(desc or ""):
        u = m.group(1) or m.group(2)
        if u and u not in out:
            out.append(u)
    return out or None


def split_top(s):
    """Split on commas that are not inside parentheses."""
    return [p.strip() for p in re.split(r",\s*(?![^()]*\))", s) if p.strip()]


def normalize_names(raw):
    """Turn a printed flag label into [(name, extra)] or [] to drop.

    extra may hold printed_as, syntax, values, aliases, desc_prefix."""
    s = clean(raw).strip()
    s = re.sub(r"\s*[:=]\s*$", "", s).strip()                               # "export=", "DISTANCE:"
    s = re.sub(r"(^|[\s|,])[–—](?=[A-Za-z])", lambda m: m.group(1) + "--", s)  # LaTeX turns "--" into "–"
    if not s:
        return []
    m = re.fullmatch(r"(?:\$?[\w.\-]*/)+[\w.\-]+\s+(-{1,2}[A-Za-z][\w\-]*)((?:[ =].*)?)", s)  # "$AMBERSOURCE/update_amber --apply-patch=<PATCH>"
    if m:
        return [(m.group(1), {"syntax": s})]
    m = re.fullmatch(r"(-{1,2}[\w\-]+)((?:\s*\|\s*-{1,2}[\w\-]+)+)", s)       # "-h | --help"
    if m:
        alts = [a.strip() for a in s.split("|")]
        return [(alts[0], {"aliases": alts[1:], "printed_as": s})]
    if re.fullmatch(r"-{1,2}[A-Za-z][\w\-]*(?:\s*,\s*-{1,2}[A-Za-z][\w\-]*)+", s):
        alts = [a.strip() for a in s.split(",")]
        if any(a.startswith("--") for a in alts) and any(not a.startswith("--") for a in alts):
            return [(alts[0], {"aliases": alts[1:], "printed_as": s})]  # "--out,-o": one option, two spellings
        return [(a, {"printed_as": s}) for a in alts]                     # "-a,-fa,-ao": options described together
    if re.fullmatch(r"-\d+", s):
        return []                                                         # "-1", "-2": values, not options
    m = re.fullmatch(r"(-{1,2})\(([\w|\\ ]+)\)(\w*)", s)                 # "--(x|y|z|r)max"
    if m:
        return [(m.group(1) + a.strip(" \\") + m.group(3), {"printed_as": s}) for a in m.group(2).split("|")]
    m = re.fullmatch(r"(-{0,2}[A-Za-z_][\w.\-]*)\s+((?:<|\{|\[|\(|#).*)", s)  # "-p <Top0>", "xfmt {a|b}", "prec <w>[.<p>]"
    if m:
        ex = {"syntax": s}
        br = re.fullmatch(r"\{([^{}]+)\}", m.group(2).strip())
        if br:
            ex["values"] = [{"value": v.strip(), "description": "", "is_default": False} for v in br.group(1).split("|")]
        return [(m.group(1), ex)]
    m = re.fullmatch(r"([A-Za-z_][\w.\-]*)\s+([\w.\-]+(?:\s*\|\s*[\w.\-]+)+)", s)  # "lig_format_sdf 0 | 1"
    if m:
        vals = [v.strip() for v in m.group(2).split("|")]
        return [(m.group(1), {"syntax": s, "values": [{"value": v, "description": "", "is_default": False} for v in vals]})]
    m = re.fullmatch(r"([a-z_][\w\-]*)\s+([A-Z][^|<>{}]*)", s)                  # "sort Sort data sets prior to write."
    if m and len(m.group(2).split()) >= 2:
        return [(m.group(1), {"desc_prefix": m.group(2)})]
    parts = split_top(s)
    if len(parts) > 1 and all(re.fullmatch(r"[A-Za-z_]\w*(\([^)]*\))?", p) for p in parts):  # "id,jd", "nx,ny,nz"
        return [(re.sub(r"\(.*\)$", "", p), {"printed_as": s}) for p in parts]
    m = re.fullmatch(r"([A-Za-z_]\w*)\(\s*([^)]*)\)", s)                        # "natr(i)", "rstwt(1)", "iatr(j,i)"
    if m:
        return [(m.group(1), {"printed_as": s})]
    if " " in s:
        return []
    if not (IDENT_RE.match(s) or s.startswith("-")):
        return []
    return [(s, {})]


def expand_arrow_label(label):
    """"r1→r4, rk2, rk3, r1a→r4a" -> [r1, r2, r3, r4, rk2, rk3, r1a, ..., r4a]; "rjcoef(1)→rjcoef(3)" -> [rjcoef]."""
    out = []
    for tok in split_top(label):
        m = re.fullmatch(r"([A-Za-z_]+)(\d+)([A-Za-z]*)\s*→\s*([A-Za-z_]+)(\d+)([A-Za-z]*)", tok)
        if m and m.group(1) == m.group(4) and m.group(3) == m.group(6) and int(m.group(2)) < int(m.group(5)) <= int(m.group(2)) + 20:
            out += [f"{m.group(1)}{i}{m.group(3)}" for i in range(int(m.group(2)), int(m.group(5)) + 1)]
            continue
        m = re.fullmatch(r"([A-Za-z_]\w*)\([^)]*\)\s*→\s*\1\([^)]*\)", tok)
        if m:
            out.append(m.group(1))
            continue
        if re.fullmatch(r"[A-Za-z_]\w*", tok):
            out.append(tok)
        else:
            return [re.sub(r"[(→].*$", "", label).strip()]
    return list(dict.fromkeys(out))


def load_context(path):
    conf = yaml.safe_load(open(path))
    rules = [(str(sec), v) for sec, v in conf["sections"].items()]
    rules.sort(key=lambda r: -len(r[0].split(".")))  # most specific first
    return rules


def ctx_for(rules, sec):
    for pre, v in rules:
        if sec == pre or sec.startswith(pre + "."):
            return None if v.get("skip") else v
    return None


NL_SENT_RES = [
    re.compile(r"(?:variables|parameters|options|flags|keywords|following)[^.]{0,40}?\b(?:are\s+)?(?:set|specified|given|located|read|placed|entered|found)?\s*(?:with)?in\s+(?:the\s+)?[`*]*&(\w+)[`*]*\s+(?:namelist|section|block)", re.I),
    re.compile(r"[`*]*&(\w+)[`*]*\s+(?:namelist|section)\s+(?:variables|parameters|input|options)", re.I),
    re.compile(r"\b(?:are|is)\s+(?:with)?in\s+(?:the\s+scope\s+of\s+)?(?:the\s+)?[`*]*&(\w+)[`*]*\s+(?:namelist|section)", re.I),
]


def list_intro_namelist(par):
    """A paragraph that introduces a list ("...the following entries:", "...namelist:") names its namelist."""
    p = par.strip().replace("&`", "`&")
    last = re.split(r"(?<=[.!?])\s+(?=[A-Z`*])", p)[-1]
    if p.endswith(":") or re.search(r"\bfollowing\b", last, re.I):
        m = NAMELIST_RE.search(last)
        if m:  # "The `&ewald` namelist has the following variables:"
            return "&" + m.group(1).lower()
        # otherwise the paragraph's first namelist, &cntrl only if nothing else is named
        # ("There are two namelist &cntrl and &gb ... the rest of the flags are in the namelist &gb.")
        nls = ["&" + x.lower() for x in NAMELIST_RE.findall(p)]
        nls = [x for x in nls if x != "&cntrl"] or nls
        if nls:
            return nls[0]
    return None


def namelist_evidence(lines):
    """Variables in the manual's own sample inputs, per (deepest) section: {sec: {var: {namelist: n}}}."""
    ev = {}
    fence, cur, sec3 = False, None, None
    for ln in lines:
        if ln == JOIN or PAGE_LINE_RE.fullmatch(ln.strip()):
            continue
        h = HEAD_RE.match(ln)
        if h and not fence:
            sec3 = h.group(2)
            continue
        if ln.strip().startswith("```"):
            fence = not fence
            cur = None
            continue
        if not fence:
            continue
        m = re.match(r"^\s*&([A-Za-z_]\w*)", ln)
        if m and m.group(1).lower() != "end":
            cur = "&" + m.group(1).lower()
            ln = ln[m.end():]
        if cur is None:
            continue
        if re.match(r"^\s*(/|&end)\s*$", ln, re.I):
            cur = None
            continue
        for v in re.findall(r"([A-Za-z_]\w*)\s*(?:\([\d,:\s]*\))?\s*=", ln.split("!")[0]):
            d = ev.setdefault(sec3, {}).setdefault(v.lower(), {})
            d[cur] = d.get(cur, 0) + 1
    return ev


def parse_file(path, rules):
    entries = []
    lines = join_split_fences(path.read_text().split("\n"))
    evidence = namelist_evidence(lines)
    page = None
    sec, h3_title, h2_title = None, "", ""
    namelist = None
    fence = False
    code_buf = []
    code_pages = []  # PDF page of each line in code_buf (a code block can cross a page break)
    cur_cmd = None  # command entry collecting syntax/args
    stack = []  # (depth, entry); depth -1 = paragraph entry whose text introduces a list of values
    pending = None  # entries waiting for their description (names printed on a line of their own)
    line_no = 0
    cmd_group = False
    usage_prog = None  # program named by the latest "usage: prog" line (for program "@usage")
    last_label = ""    # latest run-in bold label, e.g. "-5th line-" (context for codeblock_vars)

    def program_of(ctx):
        prog = ctx["program"]
        if prog == "@usage" and usage_prog:
            return usage_prog
        if prog in ("@heading", "@usage"):
            t = h3_title or h2_title
            prog = re.split(r"[\s:(,]", t.strip())[0] if t else "unknown"
        return prog

    def add_entry(name, desc, ctx, common, depth, kind=None, extra=None):
        extra = dict(extra or {})
        k = kind or ctx.get("kind", "keyword")
        if name.startswith("-") and k != "command":
            k = "cli_option"
        program = program_of(ctx)
        if k == "cli_option" and program.startswith("mdin"):
            mp = re.match(r"mdin \((.+)\)$", program)  # "mdin (gem.pmemd)" -> gem.pmemd
            program = mp.group(1) if mp else "sander / pmemd"
        if k == "command" and cur_cmd is None and ctx.get("commands"):
            k = "keyword"  # list item outside any command heading: an argument shared by many commands
            extra.setdefault("_ctx", (ctx.get("context") or "command") + " (shared argument)")
        context = extra.pop("_ctx", None) or ctx.get("context")
        if ctx.get("kind") == "cli_option" and not name.startswith("-") and k == "cli_option":
            # a non-option item inside a command-line section: input file role or input key
            if name.lower() in FILE_WORDS:
                k, context = "file", "files"
            else:
                k, context = "keyword", ctx.get("arg_context", "input keys")
        elif k == "namelist_variable":
            context = namelist
        elif k == "cli_option":
            context = "command-line"
        if extra.get("desc_prefix"):
            desc = (extra.pop("desc_prefix") + " " + (desc or "")).strip()
        desc = re.sub(r"^[:\s]+", "", desc or "")  # "- **anchor_position**: `:` this consists of ..."
        e = {"name": name, "program": program, "kind": k, "context": context, "description": desc,
             "common": common, "section": sec, "file": path.name, "page": page, "_line": line_no}
        if k == "namelist_variable" and sec:
            evs = evidence.get(sec, {}).get(name.lower()) or {}
            if len(evs) == 1 and next(iter(evs)) != namelist:
                e["context"] = next(iter(evs))
                e["context_source"] = "sample input in this section"
        mi = re.match(r"^In (&[a-z_]+)\b", desc or "") if k == "namelist_variable" else None
        if mi and mi.group(1) != e["context"]:  # pmemd 24.3: "use_axis_opt: In &ewald. For parallel runs, ..."
            e["context"] = mi.group(1)
            e["context_source"] = "description"
        dv, dsrc = find_default(desc or "", name)
        if dv is None:
            m = re.match(r"^\[([^\]]{1,40})\]", desc or "")
            if m:
                dv, dsrc = m.group(1).strip(), m.group(0)
        e["default"], e["default_source"] = dv, dsrc
        e["units"] = find_units(desc)
        for key in ("printed_as", "syntax", "aliases", "values"):
            if extra.get(key):
                e[key] = extra[key]
        entries.append(e)
        stack.append((depth, e))
        return e

    def add_named(raw, desc, ctx, common, depth, kind=None, extra=None):
        out = []
        for nm, ex in normalize_names(raw):
            if nm.lower() in JUNK_NAMES and nm[:1].isupper() or re.fullmatch(r"eg\d", nm):
                continue  # "Example:", "eg1:" (= "e.g. 1") set like flag names
            if ctx.get("kind") == "cli_option" and not nm.startswith("-") and \
                    (re.fullmatch(r"[A-Z][a-z]+(?:[A-Z][a-z]+)*|[A-Za-z]", nm)):
                continue  # "Chains", "Tag", "AtomNumber", "L": headings/fields inside command-line sections
            ex = {**(extra or {}), **ex}
            out.append(add_entry(nm, desc, ctx, common, depth, kind, ex))
        return out

    for line_no, ln in enumerate(lines, 1):
        if ln == JOIN:
            continue
        m = re.match(r"<!-- page (\d+) -->", ln)
        if m:
            page = int(m.group(1))
            continue
        if ln.strip().startswith("```"):
            if fence:
                block = "\n".join(code_buf)
                ctx = ctx_for(rules, sec or "") or {}
                um = USAGE_RE.search(block)
                if um:
                    usage_prog = um.group(1)
                if cur_cmd is not None and not cur_cmd.get("syntax"):
                    cur_cmd["syntax"] = block
                elif ctx.get("codeblock_vars") and re.search(r"^\s*[A-Za-z_]\w*\s*=\s*\S", block, re.M):
                    for e in codeblock_vars(block, ctx["codeblock_vars"], sec, path.name, page, last_label, code_pages):
                        e["_line"] = line_no
                        entries.append(e)
                if cur_cmd is None and ctx.get("cli") and re.search(r"^\s*-{1,2}[A-Za-z]", block, re.M):
                    for e in cli_options(block, ctx, sec, path.name, page, code_pages):
                        e["program"] = program_of(ctx)
                        e["_line"] = line_no
                        entries.append(e)
                code_buf, code_pages = [], []
            fence = not fence
            continue
        if fence:
            code_buf.append(ln)
            code_pages.append(page)
            continue
        h = HEAD_RE.match(ln)
        if h:
            level, num, title = len(h.group(1)), h.group(2), h.group(3).strip()
            sec = num
            stack = []
            pending = None
            last_label = ""
            if level <= 3:
                usage_prog = None
            ctx = ctx_for(rules, sec) or {}
            if level == 2:
                h2_title, h3_title = title, ""
                namelist = None
            elif level == 3:
                h3_title = title
            nls = NAMELIST_RE.findall(title)
            if nls:
                namelist = "&" + nls[0].lower()
            elif ctx.get("namelist"):
                namelist = ctx["namelist"]
            if not (ctx.get("commands") and level > ctx.get("command_level", 3) and cur_cmd is not None):
                cur_cmd = None  # deeper headings (e.g. "Options for pdb format") stay with their command
            cmd_group = False
            if ctx.get("commands") and level == ctx.get("command_level", 3):
                names = [n.strip() for n in re.split(r"\s*\|\s*|\s+/\s+|/|\s+and\s+", re.sub(r"\(.*?\)", "", title)) if n.strip()]
                if names and re.fullmatch(r"[A-Z][a-z]+(?: [A-Za-z]+)+", names[0]):
                    cmd_group = True  # "System Commands": each list item below is a command
                elif names and re.fullmatch(r"[\w.\-+ ]+", names[0]) and len(names[0]) < 40:
                    cur_cmd = {
                        "name": names[0], "aliases": names[1:], "program": program_of(ctx),
                        "kind": "command", "context": ctx.get("context", "command"), "syntax": None,
                        "args": [], "description": None, "section": num, "file": path.name, "page": page,
                        "_line": line_no,
                    }
                    entries.append(cur_cmd)
            continue
        if not ln.strip():
            continue
        um = USAGE_RE.search(clean(ln))
        if um:
            usage_prog = um.group(1)
        ctx = ctx_for(rules, sec or "")
        # run-in bold heading like "**&general namelist variables**" or "**&cntrl Namelist input:**"
        rb = re.match(r"^\*\*(.+)\*\*$", ln.strip())
        if rb:
            last_label = clean(rb.group(1))
            nls = NAMELIST_RE.findall(rb.group(1))
            rmap = (ctx_for(rules, sec or "") or {}).get("runin_namelists") or {}
            if nls:
                namelist = "&" + nls[0].lower()
            elif rmap:
                namelist = rmap.get(rb.group(1).strip(), rmap.get("*", namelist))
            stack = []
            continue
        is_list = ln.startswith((" ", "-", "|", ">"))
        if not is_list:
            for rx in NL_SENT_RES:
                mm = rx.search(ln)
                if mm:
                    namelist = "&" + mm.group(1).lower()
                    break
            else:
                nl = list_intro_namelist(ln)
                if nl:
                    namelist = nl
            while stack and stack[-1][0] < 0:  # a paragraph ends any list it introduced
                stack.pop()
        if ctx is None:
            continue
        # paragraph-form CLI option: "`--pdb PDB file` (Required, input.) ..."
        pm = re.match(r"^`(-{1,2}[A-Za-z][^`]*)`\s*(.*)$", ln.strip())
        if pm and not re.match(r"^(?:(?:and|or|flags?|options?|arguments?|keywords?)\b|,(?!\s*`-)|[.;)])", pm.group(2).strip()):
            opt = pm.group(1)
            rest_p = pm.group(2).strip()
            alias_p = []
            ma = re.match(r"^(?:,\s*`(-{1,2}[A-Za-z][\w\-]*)`|\(`(-{1,2}[A-Za-z][\w\-]*)`\))\s*(.*)$", rest_p)
            if ma:  # "`-verbose`, `-v` Print ...", "`-no-auto-record` (`-no-session`) Disable ..."
                alias_p = [ma.group(1) or ma.group(2)]
                rest_p = ma.group(3)
            mv = re.match(r"^(\*\*[^*]+\*\*|<`?[^<>]*?`?>|\{[^{}]*\})\s*(.*)$", rest_p)
            if mv:  # "`-pdbid` **ID** Download ...", "`-upb` <`filename`> `7-col file ...`"
                opt = opt + " " + clean(mv.group(1))
                rest_p = mv.group(2)
            desc = clean(rest_p)
            intro = bool(LIST_INTRO.search(desc))
            stack = []
            first = re.findall(r"-{1,2}[A-Za-z][\w\-]*", opt)[0]
            opt_names = normalize_names(opt) if re.fullmatch(r"[-\w,\s|]+", opt) else []
            if not opt_names:
                opt_names = [(first, {"syntax": opt} if " " in opt.strip() else {})]
            for nm, ex in opt_names:
                if alias_p:
                    ex = {**ex, "aliases": list(dict.fromkeys((ex.get("aliases") or []) + alias_p))}
                e = add_entry(nm, desc, ctx, False, -1 if intro else 0, "cli_option", ex)
                e["usage"] = opt
                if intro:
                    e["_list_intro"] = True
            if not intro:
                stack = []
            continue
        # paragraph-form flags: "`numthreads` **= Integer** Number of ...", "`es_cutoff, vdw_cutoff` In &cntrl, ..."
        pf = re.match(r"^`([A-Za-z_]\w*(?:\([^)`]*\))?(?:\s*,\s*[A-Za-z_]\w*(?:\([^)`]*\))?)*)`\s*(.*)$", ln.strip())
        if pf and cur_cmd is None and not ln.startswith((" ", "-")) and not pf.group(2).startswith((")", ".", ",", ";")):
            rest = pf.group(2)
            rest_clean = clean(re.sub(r"^[→:\-–\s]*(`[^`]*`)?[\s:]*", "", rest))
            names = split_top(pf.group(1))
            stack = []
            new_entries = []
            intro = bool(LIST_INTRO.search(rest_clean))
            for nm in names:
                base = re.sub(r"\(.*\)$", "", nm)
                if base.lower() in JUNK_NAMES and base[:1].isupper():
                    continue
                if ctx.get("kind") == "cli_option" and base == program_of(ctx):
                    continue  # "`metatwist` has the following command line options:" names the program
                e = add_entry(base, rest_clean, ctx, False, -1 if intro else 0)
                if base != nm or "→" in rest or len(names) > 1:
                    e["printed_as"] = clean(pf.group(0))[:80] if "→" in rest else clean(pf.group(1))
                if intro:
                    e["_list_intro"] = True
                new_entries.append(e)
            pending = new_entries if (new_entries and not rest_clean) else None
            continue
        if pending and not ln.startswith(("<!--",)):
            txt = clean(re.sub(r"^\s*(-|\d+\.)\s*", "", ln))
            for e in pending:
                e["description"] = (e["description"] + " " + txt).strip()[:800]
                if e.get("default") is None:
                    dv, dsrc = find_default(e["description"], e["name"])
                    e["default"], e["default_source"] = dv, dsrc
            if len(pending[0]["description"]) > 300 or TERM_RE.match(ln) and not ln.startswith(" "):
                pending = None
            continue
        # table rows: | name | description |
        if ln.lstrip().startswith("|") and not re.match(r"^\s*\|(\s*-+\s*\|)+\s*$", ln) and cur_cmd is None:
            cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", ln.strip().strip("|"))]
            if len(cells) >= 2:
                nm = clean(cells[0])
                d = clean(" | ".join(c for c in cells[1:] if c))
                words = re.findall(r"[A-Za-z]{2,}", d)
                if ctx.get("kind") not in ("command", "api_field") and len(nm) <= 40 and len(words) >= 3 \
                        and not re.fullmatch(r"[A-Z][a-z]+", nm):
                    add_named(nm, d, ctx, False, 0)
                    stack = []
            continue
        pv = re.match(r"^(\s*)- (=|<|>|≤|≥)\s*(.+)$", ln)  # plain value item "- = 0 text"
        t = TERM_RE.match(ln)
        # values printed as indented paragraphs under a flag item: "  1 - Per-residue decomp ..." (MMPBSA &decomp)
        nv = re.match(r"^(\s{2,})([-+]?\d+)\s+-\s+(\S.*)$", ln) if (not t and not pv and cur_cmd is None and stack) else None
        if nv:
            owner = next((ent for d_, ent in reversed(stack) if d_ >= 0 and len(nv.group(1)) == 2 * d_ + 2), None)
            if owner is not None and owner.get("kind") != "command":
                d = clean(nv.group(3))
                owner.setdefault("values", []).append({"value": nv.group(2), "description": d,
                                                       "is_default": is_default_text(d)})
                continue
        if not t and not pv and cur_cmd is None and ln.startswith("  ") and stack and \
                not ln.lstrip().startswith(("|", ">", "<!--", "*[", "- ")) and re.search(r"\bdefault", ln, re.I):
            # a paragraph nested under a flag item: cut "When igb > 0, the default is 9999.0" / "When igb==0, ... 8.0."
            lead = len(ln) - len(ln.lstrip())
            owner = next((ent for d_, ent in reversed(stack) if d_ >= 0 and lead == 2 * d_ + 2), None)
            if owner is not None and owner.get("kind") != "command":
                para = clean(ln)
                if re.search(r"(?i)\bno default\b", para) and owner.get("default") is None:
                    owner["default_source"] = para  # "(No default. This must be specified!)" (MMPBSA idecomp)
                    continue
                dv, dsrc = find_default(para, owner["name"])
                if dv is not None and dv.lower() not in STOPWORD_VALUES:
                    if owner.get("default") is None:
                        owner["default"], owner["default_source"] = dv, dsrc
                        owner["_nested_default"] = True
                        if re.match(r"\W*(when|if|otherwise|unless|for)\b", dsrc or "", re.I):
                            owner["default_conditional"] = True
                    elif owner.get("_nested_default"):  # a second case: the default depends on other settings
                        owner["default_source"] = (owner["default_source"] + " " + dsrc).strip()
                        owner["default_conditional"] = True
            continue
        if not t and not pv:
            if cur_cmd is not None and not ln.startswith(("<!--", "|", ">", "*[", " ")) and ln.strip():
                if cur_cmd["description"] is None:
                    mu = re.match(r"^Usage:\s*(.+)$", clean(ln))
                    if mu and not cur_cmd.get("syntax"):
                        cur_cmd["syntax"] = mu.group(1).strip()  # ParmEd: "Usage: chamber -top <RTF> ..."; text follows
                    else:
                        cur_cmd["description"] = clean(ln)[:600]
                        cur_cmd["_note_first"] = bool(re.match(r"(?i)^\W*note\b", clean(ln)))
                elif cur_cmd.get("_note_first") and not re.match(r"(?i)^\W*note\b", clean(ln)):
                    # cpptraj: "*Note that perres data sets ...*" printed before the paragraph that says
                    # what the command does: put that paragraph first and keep the note after it
                    cur_cmd["description"] = (clean(ln) + " " + cur_cmd["description"])[:800]
                    cur_cmd["_note_first"] = False
            continue
        if pv and not t:
            indent, op, rest = pv.groups()
            depth = len(indent) // 2
            while stack and stack[-1][0] >= depth:
                stack.pop()
            if stack:
                mv = re.match(r"^(\S+)\s*(.*)$", rest)
                parent = stack[-1][1]
                val = mv.group(1) if op == "=" else op + " " + mv.group(1)
                d = clean(mv.group(2))
                parent.setdefault("values", []).append({"value": val, "description": d,
                                                        "is_default": is_default_text(d)})
            continue
        indent, mark, name, _, colon, rest = t.groups()
        depth = len(indent) // 2
        name = clean(name).rstrip(":")
        rest = rest.strip()
        if not colon and rest.startswith(": "):
            rest = rest[2:].strip()  # "- `$AMBERSOURCE/update_amber --download-patches` : Only download ..."

        if "&" in name and NAMELIST_RE.search(name):  # "&vsolv namelist parameters": section switch
            namelist = "&" + NAMELIST_RE.search(name).group(1).lower()
            stack = []
            continue
        while stack and stack[-1][0] >= depth:
            stack.pop()
        parent = stack[-1][1] if stack else None
        vm = VALUE_RE.match(name)
        if cmd_group and not vm and depth == 0:
            cname = name.split()[0]
            entries.append({"name": cname, "aliases": [], "program": program_of(ctx), "kind": "command",
                            "context": ctx.get("context", "command"), "syntax": name if " " in name else None,
                            "args": [], "description": clean(rest), "section": sec, "file": path.name,
                            "page": page, "_line": line_no})
            continue
        if cur_cmd is not None:
            if vm and cur_cmd["args"]:
                cur_cmd["args"][-1].setdefault("values", []).append({"value": name.lstrip("= ").strip(), "description": clean(rest)})
            else:
                cur_cmd["args"].append({"arg": name, "description": clean(rest)})
            continue
        if vm:
            if parent is not None:
                val = vm.group(2).strip() if vm.group(1) == "=" else (vm.group(1) + " " + vm.group(2)).strip()
                d = clean(rest)
                parent.setdefault("values", []).append({"value": val, "description": d,
                                                        "is_default": is_default_text(d)})
            continue
        if parent is not None and parent.get("kind") != "command":
            sib_values = parent.get("values") and not parent.get("_children")
            in_desc = re.search(r"(?<![\w])" + re.escape(name) + r"(?![\w])", parent.get("description") or "") is not None
            # a paragraph that ends "...are:" owns the short items after it ("pme", "ewald"), not new flags
            intro_ok = parent.get("_list_intro") and (stack[-1][0] >= 0 or (len(clean(rest)) <= 150 and "(" not in name))
            if intro_ok or (parent.get("default") or "").strip("'’\" ").lower() == name.lower() or sib_values or \
                    (in_desc and name.isupper()):
                parent.setdefault("values", []).append({"value": name, "description": clean(rest),
                                                        "is_default": (parent.get("default") or "").lower() == name.lower()})
                continue
            parent["_children"] = True
        extra = {}
        # "- `npeak`: `(imix)` Number of peaks", "- `ihp`: `(imix,ipeak), jhp(imix,ipeak)` Atom numbers"
        ma = re.match(r"^`\(([^)`]*)\)((?:\s*,\s*[A-Za-z_]\w*\([^)`]*\))*)`\s*(.*)$", rest)
        more = []
        if ma:
            extra["printed_as"] = clean(name) + "(" + ma.group(1) + ")" + ma.group(2)
            more = [re.sub(r"\(.*$", "", x) for x in split_top(ma.group(2).lstrip(" ,"))] if ma.group(2) else []
            rest = ma.group(3)
        if ctx.get("alias_in_parens"):  # mdgx: "- **FitPoints** (nfpt): ..." (shorthand alias in parentheses)
            mp = re.match(r"^(\[[^\]]*\]\s*)?\(([A-Za-z_]\w*)(\[[^\]]*\])?\)\s*:?\s*(.*)$", rest)
            if mp:
                extra["aliases"] = [mp.group(2)]
                extra["printed_as"] = clean(name) + (mp.group(1) or "").strip() + " (" + mp.group(2) + (mp.group(3) or "") + ")"
                rest = mp.group(4)
        # arrow labels: "- `rjcoef(1)`: →`rjcoef(3)` ...", "- `r1`: →`r4, rk2, rk3, r1a`→`r4a, rk2a, rk3a` ..."
        ml = re.match(r"^((?:→\s*`[^`]*`\s*)+)(.*)$", rest)
        if ml:
            label = clean(name + ml.group(1))
            extra["printed_as"] = label
            rest = ml.group(2)
            names_l = expand_arrow_label(label)
            if len(names_l) > 1:
                desc = clean(rest)
                for nm in names_l:
                    add_entry(nm, desc, ctx, mark == "**", depth, None, {"printed_as": label})
                continue
        desc = clean(rest)
        made = add_named(name, desc, ctx, mark == "**", depth, None, extra)
        for nm2 in more:
            add_entry(nm2, desc, ctx, mark == "**", depth, None, {"printed_as": extra.get("printed_as")})
        if made and LIST_INTRO.search(desc) and not desc.endswith(("e.g.:", "i.e.:")):
            made[-1]["_list_intro"] = True
    return entries


def cli_options(block, ctx, sec, fname, page, pages=None):
    """Options in a usage/help code block. Descriptions may follow on deeper-indented lines.
    pages: the PDF page of each line of the block (default: page for all)."""
    out = []
    cur = None
    pending_lines = []  # option lines whose description did not fit the usual patterns
    lines = block.split("\n")
    first = next((i for i, x in enumerate(lines) if x.strip()), None)
    n_opt_lines = sum(1 for x in lines if re.match(r"^\s{0,12}-{1,2}[A-Za-z]", x))
    if first is not None and n_opt_lines >= 2:  # "atomtype -i input file name": first option on the program line
        mf = re.match(r"^(\s*)([A-Za-z][\w.\-]*)(\s+)(-[A-Za-z].*)$", lines[first])
        if mf and mf.group(2).lower() != "usage":
            lines[first] = " " * (len(mf.group(1)) + len(mf.group(2)) + len(mf.group(3))) + mf.group(4)
    cols = {}
    for ln in lines:
        m = OPT_LINE_RE.match(ln)
        if m and not USAGE_RE.search(ln):
            col = len(m.group(1)) + len(m.group(2)) + len(m.group(3))
            cols[col] = cols.get(col, 0) + 1
    col_main = max(cols, key=cols.get) if cols else None
    prev = ""
    usage_col = None  # column of the option on a "Usage: prog -i text" line
    for idx, ln in enumerate(lines):
        prev_line, prev = prev, ln
        um_ = USAGE_RE.search(ln)
        if um_:
            cur = None
            mu_ = re.match(r"^(\s+)(-{1,2}[A-Za-z][\w\-]*)\s+([A-Za-z][^\[\]<>|-]*)$", ln[um_.end():])
            if mu_ and not any(re.match(r"^\s*" + re.escape(mu_.group(2)) + r"\b", x) for x in lines if x is not ln):
                # "Usage: acdoctor -i  input file name": the first option is on the usage line, and
                # the next options are aligned under it ("                -f  input file format")
                usage_col = um_.end() + len(mu_.group(1))
                cur = {"name": mu_.group(2), "aliases": [], "program": ctx["program"], "kind": "cli_option",
                       "context": "command-line", "usage": mu_.group(2), "description": mu_.group(3).strip(),
                       "section": sec, "file": fname, "page": pages[idx] if pages else page, "common": False}
                out.append(cur)
            continue
        if usage_col is not None:
            ma_ = re.match(r"^\s{%d}(-{1,2}[A-Za-z][\w\-]*)\s+(\S.*)$" % usage_col, ln)
            if ma_:
                cur = {"name": ma_.group(1), "aliases": [], "program": ctx["program"], "kind": "cli_option",
                       "context": "command-line", "usage": ma_.group(1), "description": ma_.group(2).strip(),
                       "section": sec, "file": fname, "page": pages[idx] if pages else page, "common": False}
                out.append(cur)
                continue
        m = OPT_LINE_RE.match(ln) or OPT_STRICT_SEP_RE.match(ln)
        m2 = None if m else OPT_ONLY_RE.match(ln)
        m3 = None
        if not m and not m2:
            # "-ip input of atomic ...", "-l maximum path length (default is -1, ...)": one space before the text
            m3 = OPT_ONE_SPACE_RE.match(ln)
            if m3:
                d3 = m3.group(3)
                ok = (col_main is None or len(m3.group(1)) + len(m3.group(2)) + 1 == col_main) and \
                    len(d3.split()) >= 2 and not re.search(r"[./]", d3.split()[0]) and \
                    not re.search(r"(?:^|\s)-{1,2}[A-Za-z]", d3) and \
                    not re.search(r"&&|\|\s|[<>$]|\\\s*$", d3) and not prev_line.rstrip().endswith("\\") and \
                    len(re.findall(r"\b\w+\.\w+\b", d3)) < 2  # example command lines, not descriptions
                if not ok:
                    m3 = None
        if m or m2 or m3:
            if m:
                opt, desc = m.group(2).strip(), m.group(4).strip()
                if m.re is OPT_STRICT_SEP_RE and m.group(3).strip() == "" and desc.startswith("(") and desc.endswith(")"):
                    desc = desc[1:-1].strip()  # "-help (gives you this explanation ...)"
            elif m2:
                opt, desc = m2.group(1).strip(), ""
            else:
                opt, desc = m3.group(2), m3.group(3).strip()
            names = re.findall(r"(?:^|(?<=[ ,]))" + OPT_TOKEN, opt)
            if not names:
                cur = None
                continue
            cur = {"name": names[0], "aliases": [n for n in names[1:] if n != names[0]], "program": ctx["program"],
                   "kind": "cli_option", "context": "command-line", "usage": opt, "description": desc,
                   "section": sec, "file": fname, "page": pages[idx] if pages else page, "common": False}
            out.append(cur)
        elif cur is not None and ln.strip() and re.match(r"^\s{6,}\S", ln):
            cur["description"] = (cur["description"] + " " + ln.strip()).strip()
        elif not ln.strip():
            cur = None
    for e in out:
        dv, dsrc = find_default(e["description"])
        e["default"], e["default_source"] = dv, dsrc
    return out


def codeblock_vars(block, conf, sec, fname, page, label, pages=None):
    """Variables documented inside a code block (py_resp.py / pype-resp.py style):

        iqopt    = 1  reset all initial parameters to zero (default)
                 = 2  read in new initial parameters from -q unit
        qwt      = restraint weight for charges; default is 0.0005
        FORMAT   = gaussian | Read from Gaussian output files (required)
        WORK_DIR = absolute or relative path to the working directory.
                   Defaults to current directory.

    A block that says "Begin namelist with &cntrl" gives namelist variables; other blocks give keywords
    whose context names the run-in label above the block ("-7th section-")."""
    nl = NAMELIST_RE.search(block) if re.search(r"(?i)begin namelist", block) else None
    out, cur, cur_val, ind = [], None, None, 0
    group = []  # "ivary & ivary_p" followed by "= 0 ..." value lines
    for idx, ln in enumerate(block.split("\n")):
        if not ln.strip():
            cur, cur_val, group = None, None, []
            continue
        mg = re.match(r"^\s*([A-Za-z_]\w*)\s*&\s*([A-Za-z_]\w*)\s*$", ln)
        if mg:
            group = [e for e in out if e["name"] in (mg.group(1), mg.group(2))]
            cur, cur_val = None, None
            continue
        mn = re.match(r"^(\s*)([A-Za-z_]\w*)\s*=\s*(.*)$", ln)
        mv = re.match(r"^\s+=\s*(\S+)\s+(?:\|\s*)?(.*)$", ln)
        mb = re.match(r"^\s+([-+]?\d+)\s{2,}(.*)$", ln) if (cur is not None and cur.get("values")) else None
        if mn and not mv:
            rest = mn.group(3).strip()
            words = re.findall(r"\b[a-zA-Z]{3,}\b", rest)
            fv = re.match(r"^(\S+)\s*\|\s*(.*)$", rest) or re.match(r"^([-+]?\d+(?:\.\d+)?|True|False)\s{2,}(.*)$", rest)
            if not fv and (len(words) < 3 or len(rest.split()) < 3):
                cur, cur_val = None, None  # "WORK_DIR = /path/to/xyz/files" in a minimal example, not documentation
                continue
            kind = "namelist_variable" if nl else "keyword"
            ctx_label = ("&" + nl.group(1).lower()) if nl else (conf.get("context", "input file") + (f" ({label})" if label else ""))
            cur = {"name": mn.group(2), "program": conf["program"], "kind": kind, "context": ctx_label,
                   "description": "", "section": sec, "file": fname, "page": pages[idx] if pages else page,
                   "common": False, "_verbatim_default": None}
            ind = len(mn.group(1))
            if fv:
                cur_val = {"value": fv.group(1), "description": fv.group(2).strip(), "is_default": False}
                cur["values"] = [cur_val]
                cur["_value_first"] = True
            else:
                cur["description"], cur_val = rest, None
            out.append(cur)
            group = []
            continue
        if mv and (cur is not None or group):
            for tgt in ([cur] if cur is not None else group):
                cur_val = {"value": mv.group(1), "description": mv.group(2).strip(), "is_default": False}
                tgt.setdefault("values", []).append(cur_val)
            continue
        if mb:
            cur_val = {"value": mb.group(1), "description": mb.group(2).strip(), "is_default": False}
            cur["values"].append(cur_val)
            continue
        if cur is not None and len(ln) - len(ln.lstrip()) > ind:
            txt = ln.strip()
            if cur_val is not None and not re.match(r"(?i)defaults? to\b", txt):
                cur_val["description"] = (cur_val["description"] + " " + txt).strip()
            else:
                cur["description"] = (cur["description"] + " " + txt).strip()
            continue
        cur, cur_val = None, None
    for e in out:
        for v in e.get("values") or []:
            v["is_default"] = bool(re.search(r"\(default\b|\bdefault\)", v["description"], re.I))
        desc = e["description"]
        md = re.search(r"(?i)\bdefaults? to\s+(.+?)\.?(?:\s*$)", desc)
        for v in e.get("values") or []:
            md = md or re.search(r"(?i)\bdefaults? to\s+(.+?)\.?(?:\s*$)", v["description"])
        if md:
            e["default"], e["default_source"] = md.group(1).strip().strip("\"'"), md.group(0).strip()
            e["_verbatim_default"] = True
        else:
            dv, dsrc = find_default(desc, e["name"])
            e["default"], e["default_source"] = dv, dsrc
        if e.get("values") and e.pop("_value_first", False):  # "MOL2_ONLY = True | Only generate ..."
            vals = "; ".join(f"= {v['value']}: {v['description']}" for v in e["values"])
            e["description"] = (vals + " " + e["description"]).strip()[:600]
        e["units"] = find_units(desc)
    return out


# ----------------------------------------------------------------------------------------------
# supplement: prose-only variables, errata, value lists given as separate flag-like items

CLI_OPT_RE = re.compile(r"(?<![\w\-/.=])(--?[A-Za-z][\w\-]*\+?)")


def cli_scan(entries, conf, refdir, rules):
    """Command-line options that the manual names only in running text, in a command example, in a
    usage line or in a table, never in an option list. Each (program, option) that flags.json does not
    have yet gets an entry whose description is where the manual first names it: the sentence, the
    table row, or the example line. Returns notes on options it could not attribute to a program."""
    launchers = set(conf.get("launchers") or [])
    exe_map = dict(conf.get("executables") or {})
    prog_alias = conf.get("program_aliases") or {}
    sec_prog = conf.get("section_programs") or {}
    ignore = {(i["file"], i["option"]) for i in conf.get("ignore") or []}
    assign = {(i["file"], i["option"]): i["program"] for i in conf.get("assign") or []}  # manual attributions
    exclude = set(conf.get("exclude") or [])
    exclude_re = [re.compile(x) for x in conf.get("exclude_regex") or []]
    ambiguous = set(conf.get("ambiguous_words") or [])  # program names that are also words: count only *marked*
    known = {}
    for e in entries:
        toks = {e["name"], *(e.get("aliases") or [])}
        for f in ("syntax", "usage", "printed_as"):
            if e.get(f):
                toks |= set(CLI_OPT_RE.findall(e[f]))
        for a in e.get("args") or []:
            toks |= set(CLI_OPT_RE.findall(a.get("arg", "")))
        known.setdefault(e["program"], set()).update(t for t in toks if t.startswith("-"))
    file_desc = {(e["program"], e["name"]): e["description"] for e in entries if e["kind"] == "file"}
    progs = {e["program"] for e in entries if e["kind"] == "cli_option"} | set(conf.get("programs") or [])
    for tok in list(exe_map):
        progs.add(exe_map[tok])
    for p_ in progs:
        exe_map.setdefault(p_, p_)

    def is_known(prog, opt):
        return any(opt in known.get(p_, set()) for p_ in [prog] + list(prog_alias.get(prog, [])))

    def parse_cmd(text):
        t = re.sub(r"^\s*(?:\$|%|>)\s+", "", text.strip())
        t = re.sub(r"\"[^\"]*\"|'[^']*'|“[^”]*”|’[^’]*’", "STR", t)  # quoted values: -do_parallel "mpirun -np 4"
        t = re.sub(r"^(?i:usage):\s*", "", t)
        toks = t.replace("\\", " ").split()
        i = 0
        if toks and toks[0] in launchers:
            i = 1
            while i < len(toks) and toks[i].startswith("-"):
                i += 1
                if i < len(toks) and re.fullmatch(r"\d+|\$\{?\w+\}?", toks[i]):
                    i += 1
        if i >= len(toks):
            return None
        prog = exe_map.get(toks[i].split("/")[-1])
        if prog is None:
            return None
        opts = []
        for tok in toks[i + 1:]:
            if re.match(r"^(?:\||&&|;|>|<|2>)", tok):
                break
            m = re.match(r"^[\[(|]*(--?[A-Za-z][\w\-]*\+?)", tok)
            if m:
                opts.append(m.group(1))
        return prog, opts

    def opt_args(syn):
        """option -> the word that follows it in a synopsis ("-i mdin" -> mdin; "[-help]" -> None)"""
        toks = syn.replace("\\", " ").split()
        out = {}
        for i, t in enumerate(toks):
            m = re.match(r"^[\[(|]*(--?[A-Za-z][\w\-]*\+?)([\])|]*)$", t)
            if not m:
                continue
            nxt = toks[i + 1] if i + 1 < len(toks) and not m.group(2) else ""
            a = re.match(r"^\[?(<[^>]+>|[A-Za-z_#][\w.#\-]*)\]*[)|]*$", nxt)
            out.setdefault(m.group(1), a.group(1) if a and not nxt.startswith("-") else None)
        return out

    def usage_desc(prog, opt, syn):
        """description and fields for an option seen only in a synopsis"""
        arg = opt_args(syn).get(opt)
        frag = f"{opt} {arg}" if arg else opt
        d = f"Appears in the usage line as `{frag}`."
        fd = next((file_desc[(p_, arg)] for p_ in [prog] + list(prog_alias.get(prog, []))
                   if arg and (p_, arg) in file_desc), None)
        if fd:
            d += f" {arg}: {fd}"
        ex = {"usage": re.sub(r"\s+", " ", syn.strip())[:400]}
        if arg:
            ex["syntax"] = frag
        return d, ex

    found = {}  # (program, option) -> candidate entry; better sources replace worse ones
    rank = {"table": 0, "running text": 1, "usage line": 2, "command example": 3}
    unattributed = []

    def offer(prog, opt, src, desc, f, sec, page, extra=None):
        prog = assign.get((f, opt), prog)
        if opt in exclude or (f, opt) in ignore or is_known(prog, opt) or len(opt) < 2 or \
                any(x.search(opt) for x in exclude_re):
            return
        k = (prog, opt)
        old = found.get(k)
        if old is None or rank[src] < rank[old["source"]]:
            e = {"name": opt, "program": prog, "kind": "cli_option", "context": "command-line",
                 "description": desc, "common": False, "section": sec, "file": f, "page": page,
                 "default": None, "default_source": None, "units": None, "source": src, **(extra or {})}
            # same option written differently elsewhere ("--thresh" / "--threshold", "-nquad" / "--nquad")
            base = opt.lstrip("-")

            def similar(o):
                ob = o.lstrip("-")
                if o == opt or len(ob) < 3 or len(base) < 3:
                    return False
                return ob == base or (min(len(ob), len(base)) >= 3 and (ob.startswith(base) or base.startswith(ob)))
            near = sorted(o for p_ in [prog] + list(prog_alias.get(prog, [])) for o in known.get(p_, set()) if similar(o))
            if near:
                e["note"] = (f"Written `{opt}` here; the option list for {prog} has " +
                             ", ".join(f"`{o}`" for o in near) + ".")
            found[k] = e

    for path in sorted(refdir.glob("[0-9]*.md")):
        if path.name.startswith("99_"):
            continue
        raw = path.read_text().split("\n")
        lines = join_split_fences(raw)
        mc = re.search(r"Chapter: (\d+)\.", raw[0]) if raw else None
        page, sec, fence, h_title, pend = None, (mc.group(1) if mc else None), False, "", ""
        block_prog, block_syn = None, ""
        for li, ln in enumerate(lines):
            if ln == JOIN:
                continue
            m = PAGE_LINE_RE.match(ln)
            if m:
                page = int(m.group(1))
                continue
            if ln.strip().startswith("```"):
                fence = not fence
                pend, block_prog, block_syn = "", None, ""
                continue
            h = HEAD_RE.match(ln) if not fence else None
            if h:
                sec = h.group(2)
                if len(h.group(1)) <= 3:
                    h_title = h.group(3)
                continue
            if fence:
                cmd = pend + " " + ln if pend else ln
                if cmd.rstrip().endswith("\\"):
                    pend = cmd.rstrip()[:-1]
                    continue
                pend = ""
                if block_prog:
                    md_ = re.match(r"^\s*(-{1,2}[A-Za-z][\w\-]*\+?)\s{2,}(\S.*)$", cmd)
                    if md_:  # "-O  Overwrite output files if they exist." under a synopsis
                        offer(block_prog, md_.group(1), "table", clean(md_.group(2)), path.name, sec, page)
                        continue
                    if re.match(r"^\s*\[?-{1,2}[A-Za-z]", cmd):  # synopsis continued on the next line
                        for o in re.findall(r"(?:^|(?<=[\s\[|]))(-{1,2}[A-Za-z][\w\-]*\+?)", cmd):
                            d_, ex_ = usage_desc(block_prog, o, block_syn)
                            offer(block_prog, o, "usage line", d_, path.name, sec, page, ex_)
                        continue
                pc = parse_cmd(cmd)
                if pc:
                    synopsis = re.match(r"^\s*(?i:usage):", cmd) or re.search(r"\[\s*-{1,2}[A-Za-z]", cmd)
                    src = "usage line" if synopsis else "command example"
                    if synopsis:
                        block_prog, block_syn = pc[0], cmd
                        for nx in lines[li + 1:]:  # the synopsis can go on over the next lines
                            if nx == JOIN or PAGE_LINE_RE.match(nx):
                                continue
                            if nx.strip().startswith("```") or not re.match(r"^\s*\[?-{1,2}[A-Za-z]", nx) or \
                                    re.match(r"^\s*-{1,2}[A-Za-z][\w\-]*\+?\s{2,}\S", nx):
                                break
                            block_syn += " " + nx.strip()
                    for opt in pc[1]:
                        if synopsis:
                            d_, ex_ = usage_desc(pc[0], opt, block_syn)
                            offer(pc[0], opt, src, d_, path.name, sec, page, ex_)
                        else:
                            offer(pc[0], opt, src, "Appears in a command example: " + re.sub(r"\s+", " ", cmd.strip()),
                                  path.name, sec, page)
                continue
            ctx = ctx_for(rules, sec or "") or {}
            cprog = None
            if ctx.get("kind") == "cli_option" or ctx.get("cli"):
                cprog = ctx.get("program")
                if cprog in ("@heading", "@usage"):
                    w = re.split(r"[\s:(,]", re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", h_title).strip())[0]
                    cprog = exe_map.get(w)  # only a heading that names a program
            if cprog is None:  # sections without a command-line context of their own
                for k_, v_ in sorted(sec_prog.items(), key=lambda kv: -len(kv[0])):
                    if sec and (sec == k_ or sec.startswith(k_ + ".")):
                        cprog = v_
                        break
            # table row whose first cell is an option
            mt = re.match(r"^\|\s*`?(--?[A-Za-z][\w\-]*\+?)`?\s*\|(.*)$", ln)
            if mt:
                if cprog:
                    desc = clean(" ".join(c.strip() for c in mt.group(2).split("|") if c.strip()))
                    offer(cprog, mt.group(1), "table", desc, path.name, sec, page)
                continue
            spans = [(m_.group(m_.lastindex), m_.start()) for m_ in
                     re.finditer(r"`([^`]+)`|“([^”]+)”|(?<![\w*])\*(-{1,2}[A-Za-z][\w\-]*)\*(?![\w*])", ln)]
            spans += [("-" + m_.group(1), m_.start()) for m_ in re.finditer(r"(?<![\w*\-])-\*([A-Za-z][\w\-]*)\*(?![\w\-])", ln)]
            for sp, pos in spans:  # backticks, “quotes”, *-italic* and -*italic* (ambmask man page)
                sp_c = sp.strip().strip("`").strip()
                pc = parse_cmd(sp_c)
                if pc:
                    syn = bool(re.search(r"\[\s*-{1,2}[A-Za-z]", sp_c))
                    src_c = "usage line" if syn else "command example"
                    for o in pc[1]:
                        if syn:
                            d_, ex_ = usage_desc(pc[0], o, clean(sp_c))
                            offer(pc[0], o, src_c, d_, path.name, sec, page, ex_)
                        else:
                            offer(pc[0], o, src_c, "Appears in a command example: " + re.sub(r"\s+", " ", clean(sp_c)),
                                  path.name, sec, page)
                    continue
                else:
                    mo = re.match(r"^[\[(]*(--?[A-Za-z][\w\-]*\+?)", sp_c)
                    if not mo:
                        continue
                    if cprog and is_known(cprog, mo.group(1)):
                        continue  # a documented option of this section's program
                    defining = re.match(r"^\s*(?:- )?[`“*]*" + re.escape(sp_c), ln) is not None  # "- `--chk`: Read ..."
                    prog = cprog if (defining and cprog) else None
                    s0 = 0
                    for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z*`\[(“])", ln):
                        if s0 <= pos < s0 + len(sent) + 1:
                            break
                        s0 += len(sent) + 1
                    s1 = s0 + len(sent)
                    ment = []
                    for m_ in re.finditer(r"([*`]?)(?<![\w.\-])([A-Za-z][\w.\-+]*[\w+])(?![\w\-])([*`]?)", ln[s0:s1]):
                        w = m_.group(2)
                        if w in exe_map and (w not in ambiguous or (m_.group(1) and m_.group(3))):
                            ment.append((abs(s0 + m_.start(2) - pos), exe_map[w]))
                    if prog is None and ment:
                        prog = min(ment)[1]
                    elif prog is None and cprog:
                        prog = cprog
                    if prog is None:
                        o_ = mo.group(1)
                        if not (is_known_any(o_, known) or any(k_[1] == o_ for k_ in found) or o_ in exclude
                                or (path.name, o_) in ignore or any(x.search(o_) for x in exclude_re)):
                            unattributed.append(f"{path.name} {sec}: {o_}")
                        continue
                    pairs = [(prog, mo.group(1))]
                off, desc = 0, ln
                for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z*`\[(“])", ln):
                    if off <= pos < off + len(sent) + 1:
                        desc = sent
                        break
                    off += len(sent) + 1
                desc = clean(re.sub(r"^\s*(-|\d+\.)\s+", "", desc))
                for prog, opt in pairs:
                    offer(prog, opt, "running text", desc, path.name, sec, page)
    shared = {(e["name"], e["section"]) for e in found.values() if e["program"] == "sander / pmemd"}
    entries.extend(e for e in found.values()
                   if not (e["program"] in ("sander", "pmemd") and (e["name"], e["section"]) in shared))
    return unattributed


def is_known_any(opt, known):
    return any(opt in v for v in known.values())


def page_and_section(text, pos):
    pages = [(m.start(), int(m.group(1))) for m in re.finditer(r"<!-- page (\d+) -->", text)]
    heads = [(m.start(), m.group(1)) for m in re.finditer(r"(?m)^#{1,4} (\d+(?:\.\d+)*)\.? ", text)]
    page = max([(s, p) for s, p in pages if s <= pos], default=(0, None))[1]
    sec = max([(s, h) for s, h in heads if s <= pos], default=(0, None))[1]
    return page, sec


def apply_supplement(entries, sup, refdir):
    texts = {}

    def text_of(f):
        if f not in texts:
            texts[f] = (refdir / f).read_text()
        return texts[f]

    problems = []
    for a in sup.get("add") or []:
        txt = text_of(a["file"])
        parts, first = [], None
        for rx in a["text"] if isinstance(a["text"], list) else [a["text"]]:
            m = re.search(rx, txt, re.S)
            if not m:
                problems.append(f"supplement text not found for {a['name']}: {rx!r}")
                break
            parts.append(clean(m.group(0)))
            first = m.start() if first is None else first
        else:
            desc = " ".join(parts)
            page, sec = page_and_section(txt, first)
            names = a["name"] if isinstance(a["name"], list) else [a["name"]]
            for nm in names:
                e = {"name": nm, "program": a["program"], "kind": a["kind"], "context": a.get("context"),
                     "description": desc, "common": False, "section": sec, "file": a["file"], "page": page,
                     "default": None, "default_source": None, "units": find_units(desc), "source": "running text"}
                if a.get("default") is not None:
                    d = str(a["default"])
                    ev = a.get("default_evidence", d)
                    if ev not in desc:
                        problems.append(f"default evidence {ev!r} for {nm} not in its text")
                    e["default"], e["default_source"] = d, (ev if ev != d else desc)
                for key in ("printed_as", "aliases", "note", "syntax"):
                    if a.get(key):
                        e[key] = a[key]
                if a.get("values"):
                    vals = []
                    for v in a["values"]:
                        mv = re.search(v["text"], txt, re.S) if v.get("text") else None
                        if v.get("text") and not mv:
                            problems.append(f"value text not found for {nm}={v['value']}")
                        vals.append({"value": str(v["value"]), "description": clean(mv.group(0)) if mv else "",
                                     "is_default": False})
                    e["values"] = vals
                entries.append(e)
    for ps in sup.get("prose_scan") or []:
        # names found by a regex in running text and examples (CMake -D variables): description = the
        # sentence around the match, or the example line when the match is inside a code block
        seen = {(e["name"].lower(), e["file"], e.get("section")) for e in entries if e["program"] == ps["program"]}
        for fname in ps["files"]:
            txt = text_of(fname)
            fences = [(m.start(), m.end()) for m in re.finditer(r"```.*?```", txt, re.S)]
            for m in re.finditer(ps["regex"], txt):
                nm = m.group(1)
                if nm in (ps.get("exclude") or []):
                    continue
                page, sec = page_and_section(txt, m.start())
                if (nm.lower(), fname, sec) in seen:
                    continue
                seen.add((nm.lower(), fname, sec))
                ls = txt.rfind("\n", 0, m.start()) + 1
                le = txt.find("\n", m.end())
                line = txt[ls: le if le >= 0 else len(txt)]
                in_code = any(a <= m.start() < b for a, b in fences)
                if in_code and ps.get("prose_only"):
                    seen.discard((nm.lower(), fname, sec))
                    continue
                if in_code:
                    desc = "Appears in a command example: " + line.strip()
                else:
                    off, desc = 0, line
                    for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z*`\[(])", line):
                        if off <= m.start() - ls < off + len(sent) + 1:
                            desc = sent
                            break
                        off += len(sent) + 1
                    desc = clean(re.sub(r"^\s*(-|\d+\.)\s+", "", desc))
                usage = clean(m.group(0)).rstrip(".")
                entries.append({"name": nm, "printed_as": usage if usage != nm else None, "program": ps["program"],
                                "kind": ps["kind"], "context": ps.get("context"), "description": desc,
                                "common": False, "section": sec, "file": fname, "page": page, "default": None,
                                "default_source": None, "source": "running text"})
    for er in sup.get("errata") or []:
        hits = [e for e in entries if e["file"] == er["file"] and e["name"] == er["printed"]
                and (not er.get("match") or er["match"] in (e.get("description") or ""))]
        if len(hits) != 1:
            problems.append(f"erratum {er['printed']} ({er.get('match')}) matched {len(hits)} entries")
            continue
        e = hits[0]
        if er.get("name"):
            e["aliases"] = list(dict.fromkeys((e.get("aliases") or []) + [er["printed"]]))
            e["printed_as"] = er["printed"]
            e["name"] = er["name"]
        if er.get("aliases"):
            e["aliases"] = list(dict.fromkeys((e.get("aliases") or []) + er["aliases"]))
        e["note"] = er["note"]
    for ab in sup.get("absorb_values") or []:
        target = [e for e in entries if e["name"] == ab["into"] and e["file"] == ab["file"]]
        if len(target) != 1:
            problems.append(f"absorb target {ab['into']} matched {len(target)}")
            continue
        tgt = target[0]
        keep = []
        for e in entries:
            if e is not tgt and e["file"] == ab["file"] and (e.get("section") or "").startswith(ab["section"]) \
                    and re.fullmatch(ab["names"], e["name"]):
                vals = tgt.setdefault("values", [])
                old = next((v for v in vals if v["value"] == e["name"]), None)
                if old:
                    old["description"] = (old["description"] + " " + (e.get("description") or "")).strip()
                else:
                    vals.append({"value": e["name"], "description": e.get("description") or "", "is_default": False})
                continue
            keep.append(e)
        entries[:] = keep
    for cx in sup.get("contexts") or []:
        m = re.search(cx["text"], text_of(cx["file"]), re.S)
        hits = [e for e in entries if e["file"] == cx["file"] and e["program"] == cx["program"] and e["name"] == cx["name"]]
        if not m or len(hits) != 1:
            problems.append(f"context override for {cx['name']}: text found={bool(m)}, entries={len(hits)}")
            continue
        hits[0]["context"] = cx["context"]
        hits[0]["context_source"] = "running text: " + clean(m.group(0))
    for sh in sup.get("share") or []:
        txt = text_of(sh["file"])
        m = re.search(sh["text"], txt, re.S)
        if not m:
            problems.append(f"share text not found: {sh['text']!r}")
            continue
        page, sec = page_and_section(txt, m.start())
        said = clean(m.group(0))
        for nm in sh["names"]:
            src = [e for e in entries if e["name"].lower() == nm.lower() and e["program"] == sh["from"]["program"]
                   and e.get("context") == sh["from"]["context"]]
            if not src:
                problems.append(f"share source not found: {nm} in {sh['from']}")
                continue
            src = max(src, key=primary_score)
            for to in sh["to"] if isinstance(sh["to"], list) else [sh["to"]]:
                if any(e["name"].lower() == nm.lower() and e["program"] == to["program"] and e.get("context") == to["context"]
                       for e in entries):
                    continue  # already documented there
                e = {k: v for k, v in src.items() if not k.startswith("_")}
                e.update({"program": to["program"], "context": to["context"], "section": sec, "file": sh["file"],
                          "page": page, "source": "running text", "common": False,
                          "note": f"§{sec} p.{page}: \"{said}\" The description, default and values here are the ones "
                                  f"given for {src['program']} {src.get('context') or ''} in §{src['section']} "
                                  f"p.{src['page']}.",
                          "see_also": list(dict.fromkeys((src.get("see_also") or []) +
                                                         [".".join(x for x in [src["program"], src.get("context") or "",
                                                                               src["name"]] if x)]))})
                entries.append(e)
    return problems


def sample_assignments(text):
    """(namelist, var, line, comment, pos) for every assignment inside &name ... / in code blocks."""
    out = []
    fence, cur = False, None
    pos = 0
    raw = text.split("\n")
    for orig, ln in zip(raw, join_split_fences(raw)):
        lpos = pos
        pos += len(orig) + 1
        if ln == JOIN or PAGE_LINE_RE.fullmatch(ln.strip()):
            continue
        if ln.strip().startswith("```"):
            fence, cur = not fence, None
            continue
        if not fence:
            continue
        body = ln
        m = re.match(r"^\s*&([A-Za-z_]\w*)", body)
        if m and m.group(1).lower() != "end":
            cur = "&" + m.group(1).lower()
            body = body[m.end():]
        if cur is None:
            continue
        code, _, comment = body.partition("!")
        closes = bool(re.search(r"(^|\s|,)(/|&end)\s*$", code, re.I))
        for v in re.findall(r"([A-Za-z_]\w*)\s*(?:\([\d,:\s]*\))?\s*=", code):
            out.append((cur, v, ln.strip(), comment.strip(), lpos))
        if closes or re.match(r"^\s*(/|&end)\s*$", code, re.I):
            cur = None
    return out


def sample_only_entries(refdir, entries, conf, notes=None):
    """Variables that the manual uses in its own sample namelists but never defines."""
    notes = notes or {}
    skip_nl = set(conf.get("sample_skip_namelists") or [])
    file_prog = conf.get("sample_programs") or {}
    known = {}
    nl_prog = {}
    for e in entries:
        if e["kind"] == "namelist_variable":
            for n in [e["name"]] + (e.get("aliases") or []):
                known.setdefault(n.lower(), set()).add(e.get("context"))
            nl_prog.setdefault(e.get("context"), {}).setdefault(e["program"], 0)
            nl_prog[e.get("context")][e["program"]] += 1
    found = {}
    for f in sorted(refdir.glob("[0-9]*.md")):
        if f.name.startswith("99_"):
            continue
        txt = f.read_text()
        for nl, v, line, comment, pos in sample_assignments(txt):
            if nl in skip_nl or v.lower() in known:
                continue
            key = (nl, v.lower())
            if key in found:
                found[key]["_n"] += 1
                continue
            page, sec = page_and_section(txt, pos)
            progs = nl_prog.get(nl) or {}
            prog = file_prog.get(f.name) or (max(progs, key=progs.get) if progs else "mdin")
            desc = "Appears only in a sample input; the manual gives no definition."
            if comment:
                desc += " Comment on that sample line: " + comment
            found[key] = {"name": v, "program": prog, "kind": "namelist_variable", "context": nl,
                          "description": desc, "common": False, "section": sec, "file": f.name, "page": page,
                          "default": None, "default_source": None, "usage": line, "source": "sample input only",
                          "_n": 1}
            if notes.get(v):
                found[key]["note"] = notes[v]
    out = []
    for e in found.values():
        e.pop("_n")
        out.append(e)
    return out


def primary_score(e):
    s = 0
    if e["program"].startswith("mdin") and (e.get("section") or "").split(".")[0] in ("23", "24"):
        s += 100
    if e["program"] == "cmake" and e.get("file") == "02_installation.md":
        s += 100
    s += 10 * len(e.get("values") or []) + (5 if e.get("default") is not None else 0) + (3 if e.get("common") else 0)
    s += min(len(e.get("description") or ""), 400) / 100
    if (e.get("description") or "").startswith(("Appears in a command example", "Appears in the usage line",
                                                 "Appears only in a sample input")):
        s -= 5  # a place that only shows the name loses to one that explains it
    return s


def main():
    refdir, ctxfile, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    supfile = sys.argv[4] if len(sys.argv) > 4 else str(Path(ctxfile).with_name("flags_supplement.yaml"))
    rules = load_context(ctxfile)
    entries = []
    for f in sorted(refdir.glob("[0-9]*.md")):
        if f.name.startswith("99_"):
            continue
        entries += parse_file(f, rules)
    problems = []
    sup = yaml.safe_load(open(supfile)) or {} if Path(supfile).exists() else {}
    if sup:
        problems = apply_supplement(entries, sup, refdir)
        if sup.get("cli_scan"):
            for u in cli_scan(entries, sup["cli_scan"], refdir, rules):
                print("cli_scan: no program for " + u, file=sys.stderr)
    entries += sample_only_entries(refdir, entries, yaml.safe_load(open(ctxfile)), sup.get("sample_notes"))
    known = {}
    for e in entries:
        known.setdefault((e["program"], e.get("context")), set()).add(e["name"].lower())
    for e in entries:
        dv = e.get("default")
        if dv and "," in (e.get("printed_as") or "") and e.get("source") != "running text" and \
                not re.search(r"\b" + re.escape(e["name"]) + r"\s*=", e.get("default_source") or ""):
            e["default"] = None  # one text for several names ("-ge,-gv"): the default may belong to another
            continue
        if dv and dv.strip("'’\"").lower() in (e["name"].lower().lstrip("-"), e["program"].lower()):
            e["default"] = None  # "In default MCPB.py only ...", "The default IPB ..." are not defaults
            continue
        if dv and re.fullmatch(r"[A-Za-z][A-Za-z_]*", dv) and e.get("source") != "running text" and not e.get("_verbatim_default"):
            vals_l = {str(v["value"]).lower() for v in (e.get("values") or [])}
            ok = dv.lower() in WORD_DEFAULT_OK or dv.lower() in vals_l or (dv.isupper() and len(dv) > 1) or \
                (dv.lower() in known.get((e["program"], e.get("context")), set()) and dv.lower() != e["name"].lower())
            if not ok:
                e["default"] = None  # keep default_source so the reader sees the manual's wording
    for e in entries:
        src = e.get("default_source") or ""
        d = e.get("default")
        tail = src[src.find(str(d)) + len(str(d)):] if d is not None and str(d) in src else src
        if d is not None and re.search(r"\b(when|if|otherwise|unless|depend|except)\b|\bfor (?:PME|GB|sander|pmemd|CPU|GPU)\b", tail, re.I):
            e["default_conditional"] = True  # read default_source: the value applies only in some cases
    for e in entries:
        if e.get("default") is None:
            e.pop("default_conditional", None)  # a nested-paragraph default dropped by the checks above
    for e in entries:
        vals = e.get("values") or []
        flagged = [v for v in vals if v.get("is_default")]
        if e.get("default") is None and len(flagged) == 1:
            e["default"] = flagged[0]["value"]
            e["default_source"] = "value list: " + (flagged[0]["description"] or "")[:200]
    kept = []
    for e in entries:
        if e["kind"] != "command" and not e.get("description") and not e.get("values"):
            continue  # group labels such as "Theory" with nothing under them
        e["key"] = ".".join(x for x in [e["program"], e.get("context") or "", e["name"]] if x)
        kept.append(e)
    groups = {}
    for e in kept:
        groups.setdefault(e["key"], []).append(e)
    for key, grp in groups.items():
        grp_sorted = sorted(grp, key=lambda x: -primary_score(x))
        used = set()
        for i, e in enumerate(grp_sorted):
            if i == 0:
                e["id"] = key
            else:
                base = f"{key}@{e.get('section')}"
                n, cand = 1, base
                while cand in used:
                    n += 1
                    cand = f"{base}#{n}"
                e["id"] = cand
                e["see_also"] = [key]
            used.add(e["id"])
        if len(grp) > 1:
            grp_sorted[0]["see_also"] = [x["id"] for x in grp_sorted[1:]]
    order = ["id", "key", "name", "aliases", "printed_as", "program", "kind", "context", "description", "default",
             "default_conditional", "default_source", "values", "units", "syntax", "usage", "args", "common", "section", "file", "page",
             "note", "source", "context_source", "see_also"]
    final = []
    for e in kept:
        e.pop("_children", None)
        e.pop("_list_intro", None)
        e.pop("_line", None)
        e.pop("_verbatim_default", None)
        e.pop("_value_first", None)
        d = {k: e[k] for k in order if k in e and e[k] not in (None, [], "")}
        d["default"] = e.get("default")
        d["common"] = bool(e.get("common"))
        final.append({k: d[k] for k in order if k in d})
    meta = {
        "source": "Amber 2026 Reference Manual (Amber26 / AmberTools26)",
        "generated_by": "tools/build_flags.py from references/*.md + tools/flags_supplement.yaml",
        "fields": {
            "id": "unique id: key, or key@section for further places that document the same name",
            "key": "program.context.name (shared by all entries for the same name)",
            "name": "variable, keyword, command or option (errata applied; see note/printed_as)",
            "aliases": "other accepted or printed spellings given by the manual",
            "printed_as": "the label exactly as the manual prints it, when it differs from name",
            "program": "program/file that reads it (from tools/flag_context.yaml)",
            "kind": "namelist_variable | keyword | command | cli_option | file | api_field",
            "context": "namelist (&cntrl, ...), command-line, or command group",
            "description": "manual text, verbatim apart from markup",
            "default": "default value as written in the description (null if the text gives none)",
            "default_source": "the sentence the default was taken from",
            "default_conditional": "true when that sentence makes the default depend on other settings",
            "values": "allowed values listed under the entry, with their manual text",
            "units": "units named in the description",
            "syntax/usage/args": "command or option syntax as printed",
            "common": "true if the manual prints the name in bold (its 'commonly used' marker)",
            "section/file/page": "where to read the full text (page = PDF page)",
            "note": "erratum or inconsistency in the manual",
            "source": "'running text' when the manual defines it only in prose",
            "see_also": "ids of related entries: the other entries with the same key, or (shared entries) the entry the description is copied from",
        },
        "count": len(final),
        "layout": "one entry per line, so `grep '\"name\": \"ntb\"' flags.json` returns whole entries",
    }
    with open(out, "w") as fh:  # one entry per line: valid JSON that is also easy to grep
        fh.write('{"meta": ' + json.dumps(meta, ensure_ascii=False) + ',\n "entries": [\n')
        fh.write(",\n".join(json.dumps(e, ensure_ascii=False) for e in final))
        fh.write("\n]}\n")
    for p in problems:
        print("PROBLEM:", p, file=sys.stderr)
    print(len(final), "entries")


if __name__ == "__main__":
    main()
