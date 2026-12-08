#!/usr/bin/env python3
"""PDB helpers for the KAQ-Cys145 covalent complex, used by parametrize_kaq.sh. Python 3, standard library only.

  python3 kaq_prep.py complex complex.pdb complex_amber.pdb [--cys A:145] [--kaq B:9] [--expect 124,319]
      PDB for LEaP: hydrogens, CONECT and LINK records removed; the linked Cys (and any S-S Cys) renamed CYX;
      HETATM written as ATOM; TER after each chain. Prints LEaP's residue numbers and the bond line(s).
  python3 kaq_prep.py model complex.pdb KAQ_capped_heavy [--cys A:145] [--kaq B:9]
      heavy atoms of the capped model at the complex geometry: ACE (CA, C, O of the residue before KAQ),
      KAQ, NME (N, CA of the residue after KAQ), S-CH3 on C3 (SG, CB of the Cys). Writes KAQ_capped_heavy.pdb
      (atom names) and KAQ_capped_heavy.sdf (bond orders, for a program that adds hydrogens).
  python3 kaq_prep.py name KAQ_capped_heavy.pdb KAQ_capped_H.sdf KAQ_capped.pdb
      takes the model after hydrogens were added (.sdf/.mol, .mol2, .pdb or .xyz; heavy atoms not moved),
      names every hydrogen after the atom it is bonded to, checks the number of hydrogens on each atom and
      writes the model in the atom order that KAQ_resp.dat and the -tor list of parametrize_kaq.sh use.
"""
import argparse
import math
import sys

# Capped model ACE-KAQ-NME + S-CH3: (atom name, element, atom the hydrogen is bonded to). This order is the
# atom order of KAQ_capped.pdb; the atom numbers in KAQ_resp.dat (route B) refer to it.
MODEL = [
    ("CAY", "C", None), ("HY1", "H", "CAY"), ("HY2", "H", "CAY"), ("HY3", "H", "CAY"),
    ("CY", "C", None), ("OY", "O", None),                                        # 1-6   ACE cap
    ("N", "N", None), ("H", "H", "N"), ("CA", "C", None), ("HA", "H", "CA"),
    ("CB", "C", None), ("HB2", "H", "CB"), ("HB3", "H", "CB"),
    ("CG", "C", None), ("HG2", "H", "CG"), ("HG3", "H", "CG"),
    ("CD", "C", None), ("HD2", "H", "CD"), ("HD3", "H", "CD"),
    ("CE", "C", None), ("HE2", "H", "CE"), ("HE3", "H", "CE"),
    ("NZ", "N", None), ("HZ", "H", "NZ"), ("C1", "C", None), ("O1", "O", None),
    ("C2", "C", None), ("H21", "H", "C2"), ("H22", "H", "C2"),
    ("C3", "C", None), ("H31", "H", "C3"), ("H32", "H", "C3"),                  # 7-32  KAQ
    ("SQ", "S", None), ("CQ", "C", None),
    ("HQ1", "H", "CQ"), ("HQ2", "H", "CQ"), ("HQ3", "H", "CQ"),                 # 33-37 S-CH3 for Cys145
    ("C", "C", None), ("O", "O", None),                                         # 38-39 KAQ
    ("NT", "N", None), ("HNT", "H", "NT"), ("CAT", "C", None),
    ("HT1", "H", "CAT"), ("HT2", "H", "CAT"), ("HT3", "H", "CAT"),              # 40-45 NME cap
]
HEAVY = [n for n, e, p in MODEL if e != "H"]
ELEMENT = {n: e for n, e, p in MODEL}
# heavy-atom bonds of the model with bond orders (for the sdf)
BONDS = [("CAY", "CY", 1), ("CY", "OY", 2), ("CY", "N", 1), ("N", "CA", 1), ("CA", "CB", 1), ("CB", "CG", 1),
         ("CG", "CD", 1), ("CD", "CE", 1), ("CE", "NZ", 1), ("NZ", "C1", 1), ("C1", "O1", 2), ("C1", "C2", 1),
         ("C2", "C3", 1), ("C3", "SQ", 1), ("SQ", "CQ", 1), ("CA", "C", 1), ("C", "O", 2), ("C", "NT", 1),
         ("NT", "CAT", 1)]
# heavy atoms of KAQ in the PDB (the user's names) and where the cap atoms come from
KAQ_HEAVY = ["N", "CA", "C", "O", "CB", "CG", "CD", "CE", "NZ", "C1", "O1", "C2", "C3"]
SOURCE = {"CAY": ("prev", "CA"), "CY": ("prev", "C"), "OY": ("prev", "O"),
          "SQ": ("cys", "SG"), "CQ": ("cys", "CB"), "NT": ("next", "N"), "CAT": ("next", "CA")}


def die(msg):
    sys.exit("ERROR: " + msg)


def dist(a, b):
    return math.sqrt(sum((p - q) ** 2 for p, q in zip(a, b)))


def element_of(name, column):
    """Element from PDB columns 77-78, else the first letter of the atom name (proteins: C, H, N, O, S)."""
    e = column.strip()
    if not e:
        letters = [c for c in name if c.isalpha()]
        e = letters[0] if letters else ""
    return e.capitalize()


def read_pdb(path):
    """ATOM/HETATM records of the first model, in file order. 'ter' is True on the first atom after a TER."""
    atoms, ter, alts = [], False, set()
    with open(path) as f:
        for line in f:
            rec = line[:6].strip()
            if rec == "ENDMDL":
                break
            if rec == "TER":
                ter = True
                continue
            if rec not in ("ATOM", "HETATM"):
                continue
            line = line.rstrip("\r\n").ljust(80)
            if line[16] not in (" ", "A"):            # alternate locations: keep blank or A (13.1 p.238)
                alts.add(line[16])
                continue
            name = line[12:16].strip()
            atoms.append({"name": name, "resn": line[17:20].strip(), "chain": line[21],
                          "resi": int(line[22:26]), "icode": line[26],
                          "xyz": (float(line[30:38]), float(line[38:46]), float(line[46:54])),
                          "elem": element_of(name, line[76:78]), "line": line, "ter": ter})
            ter = False
    if alts:
        print("note: alternate locations %s skipped; A (or blank) kept" % ",".join(sorted(alts)))
    return atoms


def residues(atoms):
    """Residues in file order; a new residue starts at a TER or when chain, number, insertion code or name change."""
    res = []
    for a in atoms:
        key = (a["chain"], a["resi"], a["icode"], a["resn"])
        if not res or a["ter"] or key != res[-1]["key"]:
            res.append({"key": key, "chain": a["chain"], "resi": a["resi"], "icode": a["icode"],
                        "resn": a["resn"], "atoms": {}, "list": [], "ter": a["ter"]})
        r = res[-1]
        if a["name"] in r["atoms"]:
            print("warning: duplicate atom %s in %s %s%d; first kept" % (a["name"], r["resn"], r["chain"], r["resi"]))
            continue
        r["atoms"][a["name"]] = a
        r["list"].append(a)
    for i, r in enumerate(res):
        r["leap"] = i + 1                             # loadPdb numbers residues 1..N in file order (14.6.29 p.271)
        r["new_segment"] = i == 0 or r["ter"] or r["chain"] != res[i - 1]["chain"]
    return res


def parse_id(text):
    try:
        chain, num = text.split(":")
        return chain if chain else " ", int(num)
    except ValueError:
        die("residue id %r: use chain:number, e.g. A:145" % text)


def find(res, ident, what):
    chain, num = parse_id(ident)
    hits = [r for r in res if r["chain"] == chain and r["resi"] == num]
    if len(hits) != 1:
        die("%s %s: found %d residues with chain %r and number %d" % (what, ident, len(hits), chain, num))
    return hits[0]


def label(r):
    return "%s %s%d%s" % (r["resn"], r["chain"].strip(), r["resi"], r["icode"].strip())


def heavy_only(atoms):
    return [a for a in atoms if a["elem"] not in ("H", "D")]


def check_kaq_atoms(kaq):
    names = set(kaq["atoms"])
    missing = [n for n in KAQ_HEAVY if n not in names]
    extra = sorted(names - set(KAQ_HEAVY))
    if missing or extra:
        die("KAQ heavy atoms must be %s (names of KAQ.lib); missing %s, not in KAQ.lib %s"
            % (" ".join(KAQ_HEAVY), missing or "none", extra or "none"))


def cmd_complex(args):
    res = residues(heavy_only(read_pdb(args.pdb)))
    cys, kaq = find(res, args.cys, "Cys"), find(res, args.kaq, "KAQ")
    if cys["resn"] not in ("CYS", "CYX"):
        die("%s is %s, not CYS" % (args.cys, cys["resn"]))
    if kaq["resn"] != "KAQ":
        die("%s is %s, not KAQ" % (args.kaq, kaq["resn"]))
    check_kaq_atoms(kaq)
    if "SG" not in cys["atoms"]:
        die("no SG in %s" % label(cys))
    d_link = dist(cys["atoms"]["SG"]["xyz"], kaq["atoms"]["C3"]["xyz"])
    cys["resn"] = "CYX"                               # bare S, no HG (13.2 p.238)

    # disulfides: SG-SG below 2.5 A, as pdb4amber does (13.4 p.241); both become CYX and need a bond line
    ss = []
    cyst = [r for r in res if r is not cys and r["resn"] in ("CYS", "CYX") and "SG" in r["atoms"]]
    for i, r1 in enumerate(cyst):
        for r2 in cyst[i + 1:]:
            if dist(r1["atoms"]["SG"]["xyz"], r2["atoms"]["SG"]["xyz"]) < 2.5:
                r1["resn"] = r2["resn"] = "CYX"
                ss.append((r1, r2))
    paired = {id(r) for p in ss for r in p}
    lone_cyx = [r for r in cyst if r["resn"] == "CYX" and id(r) not in paired]
    near = [r for r in cyst if id(r) not in paired and dist(r["atoms"]["SG"]["xyz"], kaq["atoms"]["C3"]["xyz"]) < 2.5]

    # chain breaks inside a segment: LEaP would bond them (14.6.29 p.271)
    gaps = []
    for r0, r1 in zip(res, res[1:]):
        if not r1["new_segment"] and "C" in r0["atoms"] and "N" in r1["atoms"]:
            d = dist(r0["atoms"]["C"]["xyz"], r1["atoms"]["N"]["xyz"])
            if d > 2.0:
                gaps.append((r0, r1, d))

    n = 0
    with open(args.out, "w") as f:
        for r in res:
            if r["new_segment"] and n:
                f.write("TER\n")
            for a in r["list"]:
                n += 1
                line = a["line"]
                f.write(("ATOM  %5d%s %3s%s" % (n % 100000, line[11:16], r["resn"], line[20:])).rstrip() + "\n")
        f.write("TER\nEND\n")

    print("wrote %s: %d heavy atoms, %d residues; no hydrogens, CONECT or LINK records" % (args.out, n, len(res)))
    print("LEaP residue numbers are 1..N in file order (14.6.29 p.271, 13.3 p.239):")
    seg = []
    for r in res:
        if r["new_segment"]:
            seg.append([r, r])
        seg[-1][1] = r
    for first, last in seg:
        print("  chain %s: %s to %s -> LEaP %d-%d (%d residues; LEaP makes the ends charged termini, 13.3 p.239)"
              % (first["chain"].strip() or "-", label(first), label(last), first["leap"], last["leap"],
                 last["leap"] - first["leap"] + 1))
    print("  linked Cys %s -> %d (written as CYX)" % (args.cys, cys["leap"]))
    print("  KAQ        %s -> %d" % (args.kaq, kaq["leap"]))
    print("bond line:  bond complex.%d.SG complex.%d.C3     (SG-C3 in the PDB: %.2f A)"
          % (cys["leap"], kaq["leap"], d_link))
    status = 0
    if not 1.6 <= d_link <= 2.1:
        print("WARNING: SG-C3 is %.2f A; a thioether bond is about 1.8 A. Check the residue ids." % d_link)
    for r1, r2 in ss:
        print("disulfide (renamed CYX): bond complex.%d.SG complex.%d.SG   (%s - %s); add it to build_complex.leap"
              % (r1["leap"], r2["leap"], label(r1), label(r2)))
    for r in lone_cyx:
        print("WARNING: %s (LEaP %d) is CYX but has no SG partner: rename it CYS or add its bond" % (label(r), r["leap"]))
    for r in near:
        print("WARNING: SG of %s is within 2.5 A of KAQ C3: is this the linked Cys?" % label(r))
    for r0, r1, d in gaps:
        print("WARNING: C-N %.2f A between %s and %s (LEaP %d-%d): a gap; add TER (and caps) or fill it (13.3 p.239)"
              % (d, label(r0), label(r1), r0["leap"], r1["leap"]))
    his = [r for r in res if r["resn"] == "HIS"]
    if his:
        print("HIS (LEaP makes them HIE, 13.2 p.238; rename HID/HIP where needed): LEaP %s"
              % " ".join(str(r["leap"]) for r in his))
    if args.expect:
        want = tuple(int(x) for x in args.expect.split(","))
        if want != (cys["leap"], kaq["leap"]):
            print("ERROR: build_complex.leap has bond complex.%d.SG complex.%d.C3; change it to the line above"
                  % want)
            status = 1
    sys.exit(status)


def write_pdb(path, names, xyz):
    with open(path, "w") as f:
        for i, n in enumerate(names, 1):
            x, y, z = xyz[n]
            f.write("ATOM  %5d %-4s KAQ X   1    %8.3f%8.3f%8.3f  1.00  0.00          %2s\n"
                    % (i, " " + n if len(n) < 4 else n, x, y, z, ELEMENT[n]))
        f.write("END\n")


def cmd_model(args):
    res = residues(heavy_only(read_pdb(args.pdb)))
    kaq, cys = find(res, args.kaq, "KAQ"), find(res, args.cys, "Cys")
    check_kaq_atoms(kaq)
    k = next(i for i, r in enumerate(res) if r is kaq)
    if kaq["new_segment"] or k + 1 == len(res) or res[k + 1]["new_segment"]:
        die("KAQ is at a chain end; the capped model needs the residues on both sides")
    src = {"prev": res[k - 1], "next": res[k + 1], "cys": cys, "kaq": kaq}
    xyz = {}
    for n in HEAVY:
        which, pdb_name = SOURCE.get(n, ("kaq", n))
        r = src[which]
        if pdb_name not in r["atoms"]:
            die("atom %s of %s is missing (needed for model atom %s)" % (pdb_name, label(r), n))
        xyz[n] = r["atoms"][pdb_name]["xyz"]
    for a, b, order in BONDS:
        d = dist(xyz[a], xyz[b])
        if not 1.1 <= d <= 2.0:
            print("WARNING: model bond %s-%s is %.2f A" % (a, b, d))
    write_pdb(args.out + ".pdb", HEAVY, xyz)
    idx = {n: i for i, n in enumerate(HEAVY, 1)}
    with open(args.out + ".sdf", "w") as f:
        f.write("%s\n  kaq_prep.py\n\n" % args.out)
        f.write("%3d%3d  0  0  0  0  0  0  0  0999 V2000\n" % (len(HEAVY), len(BONDS)))
        for n in HEAVY:
            f.write("%10.4f%10.4f%10.4f %-3s 0  0  0  0  0  0  0  0  0  0  0  0\n" % (xyz[n] + (ELEMENT[n],)))
        for a, b, order in BONDS:
            f.write("%3d%3d%3d  0\n" % (idx[a], idx[b], order))
        f.write("M  END\n$$$$\n")
    print("wrote %s.pdb and %s.sdf: %d heavy atoms; ACE from %s, NME from %s, S-CH3 from %s"
          % (args.out, args.out, len(HEAVY), label(src["prev"]), label(src["next"]), label(cys)))
    print("add hydrogens (25 expected) without moving these atoms, then name them: kaq_prep.py name (parametrize_kaq.sh name)")


def read_any(path):
    """(element, xyz) of every atom of a pdb, sdf/mol (V2000), mol2 or xyz file."""
    low = path.lower()
    out = []
    with open(path) as f:
        lines = f.read().splitlines()
    if low.endswith((".sdf", ".mol")):
        nat = int(lines[3][:3])
        for line in lines[4:4 + nat]:
            out.append((line[31:34].strip().capitalize(), (float(line[0:10]), float(line[10:20]), float(line[20:30]))))
    elif low.endswith(".mol2"):
        on = False
        for line in lines:
            if line.startswith("@<TRIPOS>"):
                on = line.strip() == "@<TRIPOS>ATOM"
                continue
            w = line.split()
            if on and len(w) >= 6:
                out.append((w[5].split(".")[0].capitalize(), (float(w[2]), float(w[3]), float(w[4]))))
    elif low.endswith(".xyz"):
        nat = int(lines[0].split()[0])
        for line in lines[2:2 + nat]:
            w = line.split()
            out.append((w[0].capitalize(), (float(w[1]), float(w[2]), float(w[3]))))
    else:
        for a in read_pdb(path):
            out.append((a["elem"], a["xyz"]))
    return out


def cmd_name(args):
    ref = {a["name"]: a["xyz"] for a in read_pdb(args.ref)}
    if sorted(ref) != sorted(HEAVY):
        die("%s must hold the %d heavy atoms written by 'kaq_prep.py model'" % (args.ref, len(HEAVY)))
    atoms = read_any(args.hmodel)
    heavy = [(e, x) for e, x in atoms if e != "H"]
    hyd = [x for e, x in atoms if e == "H"]
    if len(heavy) != len(HEAVY):
        die("%s has %d heavy atoms, the model %d" % (args.hmodel, len(heavy), len(HEAVY)))
    xyz, taken = {}, set()
    for e, x in heavy:
        best = min(HEAVY, key=lambda n: dist(ref[n], x))
        if dist(ref[best], x) > 0.3 or ELEMENT[best] != e or best in taken:
            die("heavy atom %s at (%.3f %.3f %.3f) of %s matches no model atom: add the hydrogens without moving "
                "or renaming the heavy atoms" % ((e,) + x + (args.hmodel,)))
        taken.add(best)
        xyz[best] = x
    found = {n: [] for n in HEAVY}
    for x in hyd:
        parent = min(HEAVY, key=lambda n: dist(xyz[n], x))
        if dist(xyz[parent], x) > 1.3:
            die("hydrogen at (%.3f %.3f %.3f) is %.2f A from the nearest heavy atom" % (x + (dist(xyz[parent], x),)))
        found[parent].append(x)
    bad = []
    for n in HEAVY:
        want = [h for h, e, p in MODEL if p == n]
        if len(found[n]) != len(want):
            bad.append("%s has %d H, expected %d" % (n, len(found[n]), len(want)))
        for h, x in zip(want, found[n]):
            xyz[h] = x
    if bad:
        die("wrong protonation (KAQ is a neutral amide; caps CH3, NH; C3 and C2 are CH2): " + "; ".join(bad))
    write_pdb(args.out, [n for n, e, p in MODEL], xyz)
    print("wrote %s: %d atoms in the order of KAQ_resp.dat; hydrogens named after their atoms" % (args.out, len(MODEL)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("complex")
    p.add_argument("pdb")
    p.add_argument("out")
    p.add_argument("--cys", default="A:145")
    p.add_argument("--kaq", default="B:9")
    p.add_argument("--expect", default="", help="LEaP numbers of Cys and KAQ in build_complex.leap, e.g. 124,319")
    p.set_defaults(func=cmd_complex)
    p = sub.add_parser("model")
    p.add_argument("pdb")
    p.add_argument("out", help="output prefix; writes OUT.pdb and OUT.sdf")
    p.add_argument("--cys", default="A:145")
    p.add_argument("--kaq", default="B:9")
    p.set_defaults(func=cmd_model)
    p = sub.add_parser("name")
    p.add_argument("ref", help="heavy-atom model from 'model' (.pdb)")
    p.add_argument("hmodel", help="the model with hydrogens added")
    p.add_argument("out")
    p.set_defaults(func=cmd_name)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
