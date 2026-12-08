#!/usr/bin/env python3
"""
kaq_param.py -- parametrize KAQ (N6-acryloyl-L-lysine after thia-Michael addition to a
Cys SG) for Amber ff19SB, and build/check the covalent protein-peptide complex.

Chemistry of the residue as it exists in the complex (neutral, net charge 0):
    backbone N(H)-CA(HA)-C(=O)
    side chain CB-CG-CD-CE-NZ(HZ)-C1(=O1)-C2H2-C3H2-[SG of Cys145]

Sub-commands (python3 kaq_param.py <command> -h for options):
  prep-pdb      clean complex.pdb for tleap (strip H, CYS 145 -> CYX, TER only between
                chains), check KAQ atom names and the SG-C3 distance, verify the tleap
                residue numbers used in build_system.leap, write disulfides.leap
  build-model   build the RESP model ACE-KAQ(S-CH3)-NME in an alpha and a beta backbone
                conformation; write Gaussian inputs (HF/6-31G* opt with phi/psi frozen,
                then HF/6-31G* MK ESP) and an equivalent Psi4 script per conformation
  resp-inputs   write the two-stage, two-conformation RESP inputs resp1.in / resp2.in
  cmap          give KAQ the ff19SB LYS CMAP (frcmod.KAQ_cmap)
  assemble      RESP charges + ff19SB atom types -> KAQ.mol2, plus frcmod.KAQ with every
                bonded term that the loaded ff19SB files do not already contain
  check-prmtop  check a prmtop: total charge, KAQ charge, C3-SG bond, CMAP coverage

Only the Python 3 standard library is needed (numpy only inside the optional Psi4 scripts).
"""
import argparse
import math
import os
import re
import sys
from itertools import combinations

# =============================================================================
# 1. RESP model compound: ACE-KAQ-NME with the Cys145 side chain mimicked by S-CH3
# =============================================================================
# Order of this table = atom order in the QM inputs, the ESP files and the RESP inputs.
MODEL_ATOMS = [
    ("ACE", "CH3", "C"), ("ACE", "HH31", "H"), ("ACE", "HH32", "H"), ("ACE", "HH33", "H"),
    ("ACE", "C", "C"), ("ACE", "O", "O"),
    ("KAQ", "N", "N"), ("KAQ", "H", "H"), ("KAQ", "CA", "C"), ("KAQ", "HA", "H"),
    ("KAQ", "CB", "C"), ("KAQ", "HB2", "H"), ("KAQ", "HB3", "H"),
    ("KAQ", "CG", "C"), ("KAQ", "HG2", "H"), ("KAQ", "HG3", "H"),
    ("KAQ", "CD", "C"), ("KAQ", "HD2", "H"), ("KAQ", "HD3", "H"),
    ("KAQ", "CE", "C"), ("KAQ", "HE2", "H"), ("KAQ", "HE3", "H"),
    ("KAQ", "NZ", "N"), ("KAQ", "HZ", "H"), ("KAQ", "C1", "C"), ("KAQ", "O1", "O"),
    ("KAQ", "C2", "C"), ("KAQ", "H21", "H"), ("KAQ", "H22", "H"),
    ("KAQ", "C3", "C"), ("KAQ", "H31", "H"), ("KAQ", "H32", "H"),
    ("KAQ", "C", "C"), ("KAQ", "O", "O"),
    ("SMC", "SG", "S"), ("SMC", "CM", "C"), ("SMC", "HM1", "H"), ("SMC", "HM2", "H"),
    ("SMC", "HM3", "H"),
    ("NME", "N", "N"), ("NME", "H", "H"), ("NME", "CH3", "C"), ("NME", "HH31", "H"),
    ("NME", "HH32", "H"), ("NME", "HH33", "H"),
]
RESSEQ = {"ACE": 1, "KAQ": 2, "SMC": 3, "NME": 4}
ZNUM = {"H": 1, "C": 6, "N": 7, "O": 8, "S": 16}

# Charges held fixed in the RESP fit.
#  * ACE / NME caps: standard Amber (ff94 -> ff19SB) cap charges, each cap sums to 0.
#  * KAQ N, H, C, O: the ff19SB backbone charges of neutral residues.
#  * SG: the CYX SG charge, i.e. the charge Cys145 SG really carries in the simulation.
# The methyl of the S-CH3 cap stands for the rest of CYX and is constrained to
# +0.1081 (= -q(SG)), so the cap is neutral like CYX.  Together this forces
# q(KAQ) = 0 exactly: free KAQ atoms (CA, HA, side chain) sum to +0.1144.
FIXED = {
    ("ACE", "CH3"): -0.3662, ("ACE", "HH31"): 0.1123, ("ACE", "HH32"): 0.1123,
    ("ACE", "HH33"): 0.1123, ("ACE", "C"): 0.5972, ("ACE", "O"): -0.5679,
    ("KAQ", "N"): -0.4157, ("KAQ", "H"): 0.2719, ("KAQ", "C"): 0.5973, ("KAQ", "O"): -0.5679,
    ("SMC", "SG"): -0.1081,
    ("NME", "N"): -0.4157, ("NME", "H"): 0.2719, ("NME", "CH3"): -0.1490,
    ("NME", "HH31"): 0.0976, ("NME", "HH32"): 0.0976, ("NME", "HH33"): 0.0976,
}
METHYL_GROUP = [("SMC", "CM"), ("SMC", "HM1"), ("SMC", "HM2"), ("SMC", "HM3")]
METHYL_CHARGE = 0.1081
# CH2 groups re-fitted in RESP stage 2 (hydrogens equivalenced); everything else frozen.
STAGE2_GROUPS = [("CB", ("HB2", "HB3")), ("CG", ("HG2", "HG3")), ("CD", ("HD2", "HD3")),
                 ("CE", ("HE2", "HE3")), ("C2", ("H21", "H22")), ("C3", ("H31", "H32"))]

# KAQ residue (atom order of the final template) and its internal bonds
KAQ_ATOMS = ["N", "H", "CA", "HA", "CB", "HB2", "HB3", "CG", "HG2", "HG3", "CD", "HD2",
             "HD3", "CE", "HE2", "HE3", "NZ", "HZ", "C1", "O1", "C2", "H21", "H22", "C3",
             "H31", "H32", "C", "O"]
KAQ_BONDS = [("N", "H"), ("N", "CA"), ("CA", "HA"), ("CA", "CB"), ("CA", "C"), ("C", "O"),
             ("CB", "HB2"), ("CB", "HB3"), ("CB", "CG"), ("CG", "HG2"), ("CG", "HG3"),
             ("CG", "CD"), ("CD", "HD2"), ("CD", "HD3"), ("CD", "CE"), ("CE", "HE2"),
             ("CE", "HE3"), ("CE", "NZ"), ("NZ", "HZ"), ("NZ", "C1"), ("C1", "O1"),
             ("C1", "C2"), ("C2", "H21"), ("C2", "H22"), ("C2", "C3"), ("C3", "H31"),
             ("C3", "H32")]
KAQ_HEAVY = [a for a in KAQ_ATOMS if not a.startswith("H")]

# KAQ atom types.  None = copy the type of the same-named atom of ff19SB LYS (read from the
# installed library), so backbone/CB..CE torsions, CMAP atom types etc. are exactly Lys'.
KAQ_TYPES = {
    "N": None, "H": None, "CA": None, "HA": None, "CB": None, "HB2": None, "HB3": None,
    "CG": None, "HG2": None, "HG3": None, "CD": None, "HD2": None, "HD3": None, "CE": None,
    "HE2": "H1", "HE3": "H1",      # Lys has HP (next to NH3+); next to a neutral amide N -> H1
    "NZ": "N", "HZ": "H",          # secondary amide N-H, as in the peptide backbone
    "C1": "C", "O1": "O",          # amide carbonyl
    "C2": "CT", "H21": "HC", "H22": "HC",  # CH2 alpha to C=O
    "C3": "CT", "H31": "H1", "H32": "H1",  # CH2 bonded to S (as Cys CB / Met CG)
    "C": None, "O": None,
}
# Fallback if the ff19SB library cannot be read (ff14SB/ff19SB Lys types)
LYS_FALLBACK = {"N": "N", "H": "H", "CA": "XC", "HA": "H1", "CB": "C8", "HB2": "HC",
                "HB3": "HC", "CG": "C8", "HG2": "HC", "HG3": "HC", "CD": "C8", "HD2": "HC",
                "HD3": "HC", "CE": "C8", "HE2": "HP", "HE3": "HP", "C": "C", "O": "O"}
CYX_FALLBACK = {"N": "N", "CA": "XC", "CB": "2C", "HB2": "H1", "HB3": "H1", "SG": "S",
                "C": "C", "O": "O"}


def model_index(res, name):
    """1-based index of an atom of the model compound."""
    for i, (r, n, _e) in enumerate(MODEL_ATOMS):
        if r == res and n == name:
            return i + 1
    raise KeyError((res, name))


# ---------------------------------------------------------------- vector helpers
def _sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _norm(a):
    return math.sqrt(_dot(a, a))


def _unit(a):
    n = _norm(a)
    return [a[0] / n, a[1] / n, a[2] / n]


def dist(a, b):
    return _norm(_sub(a, b))


def angle(a, b, c):
    u, v = _sub(a, b), _sub(c, b)
    return math.degrees(math.acos(max(-1.0, min(1.0, _dot(u, v) / (_norm(u) * _norm(v))))))


def dihedral(p0, p1, p2, p3):
    """IUPAC dihedral angle p0-p1-p2-p3 in degrees."""
    b0, b1, b2 = _sub(p0, p1), _unit(_sub(p2, p1)), _sub(p3, p2)
    v = _sub(b0, [x * _dot(b0, b1) for x in b1])
    w = _sub(b2, [x * _dot(b2, b1) for x in b1])
    return math.degrees(math.atan2(_dot(_cross(b1, v), w), _dot(v, w)))


def place(a, b, c, r, theta, tors):
    """NeRF: position of d with |cd| = r, angle(b,c,d) = theta, dihedral(a,b,c,d) = tors."""
    th, ph = math.radians(theta), math.radians(tors)
    bc = _unit(_sub(c, b))
    n = _unit(_cross(_sub(b, a), bc))
    m = _cross(n, bc)
    d2 = [-r * math.cos(th), r * math.sin(th) * math.cos(ph), r * math.sin(th) * math.sin(ph)]
    return [c[i] + d2[0] * bc[i] + d2[1] * m[i] + d2[2] * n[i] for i in range(3)]


def build_model(phi, psi, chi=(-65.0, 180.0, 180.0, 180.0, 180.0)):
    """Coordinates (Angstrom) of ACE-KAQ(S-CH3)-NME, all-trans side chain, L configuration.
    Returns a list of [x, y, z] in MODEL_ATOMS order."""
    c1, c2, c3, c4, c5 = chi
    X = {"ACE.CH3": [0.0, 0.0, 0.0], "ACE.C": [1.522, 0.0, 0.0]}
    X["ACE.O"] = place([0.0, 1.0, 0.0], X["ACE.CH3"], X["ACE.C"], 1.229, 120.4, 0.0)
    X["KAQ.N"] = place(X["ACE.O"], X["ACE.CH3"], X["ACE.C"], 1.335, 116.6, 180.0)
    Z = [
        ("KAQ.CA", "ACE.CH3", "ACE.C", "KAQ.N", 1.449, 121.9, 180.0),   # omega trans
        ("KAQ.H", "ACE.CH3", "ACE.C", "KAQ.N", 1.010, 119.8, 0.0),
        ("KAQ.C", "ACE.C", "KAQ.N", "KAQ.CA", 1.522, 111.1, phi),
        ("KAQ.HA", "ACE.C", "KAQ.N", "KAQ.CA", 1.090, 109.5, phi + 120.0),
        ("KAQ.CB", "ACE.C", "KAQ.N", "KAQ.CA", 1.526, 111.1, phi - 120.0),  # L-amino acid
        ("NME.N", "KAQ.N", "KAQ.CA", "KAQ.C", 1.335, 116.6, psi),
        ("KAQ.O", "KAQ.N", "KAQ.CA", "KAQ.C", 1.229, 120.4, psi + 180.0),
        ("NME.H", "KAQ.CA", "KAQ.C", "NME.N", 1.010, 119.8, 0.0),
        ("NME.CH3", "KAQ.CA", "KAQ.C", "NME.N", 1.449, 121.9, 180.0),
        ("NME.HH31", "KAQ.C", "NME.N", "NME.CH3", 1.090, 109.5, 180.0),
        ("NME.HH32", "KAQ.C", "NME.N", "NME.CH3", 1.090, 109.5, 60.0),
        ("NME.HH33", "KAQ.C", "NME.N", "NME.CH3", 1.090, 109.5, -60.0),
        ("ACE.HH31", "KAQ.N", "ACE.C", "ACE.CH3", 1.090, 109.5, 180.0),
        ("ACE.HH32", "KAQ.N", "ACE.C", "ACE.CH3", 1.090, 109.5, 60.0),
        ("ACE.HH33", "KAQ.N", "ACE.C", "ACE.CH3", 1.090, 109.5, -60.0),
        ("KAQ.CG", "KAQ.N", "KAQ.CA", "KAQ.CB", 1.526, 114.0, c1),
        ("KAQ.HB2", "KAQ.N", "KAQ.CA", "KAQ.CB", 1.090, 109.5, c1 + 120.0),
        ("KAQ.HB3", "KAQ.N", "KAQ.CA", "KAQ.CB", 1.090, 109.5, c1 - 120.0),
        ("KAQ.CD", "KAQ.CA", "KAQ.CB", "KAQ.CG", 1.526, 111.5, c2),
        ("KAQ.HG2", "KAQ.CA", "KAQ.CB", "KAQ.CG", 1.090, 109.5, c2 + 120.0),
        ("KAQ.HG3", "KAQ.CA", "KAQ.CB", "KAQ.CG", 1.090, 109.5, c2 - 120.0),
        ("KAQ.CE", "KAQ.CB", "KAQ.CG", "KAQ.CD", 1.526, 111.5, c3),
        ("KAQ.HD2", "KAQ.CB", "KAQ.CG", "KAQ.CD", 1.090, 109.5, c3 + 120.0),
        ("KAQ.HD3", "KAQ.CB", "KAQ.CG", "KAQ.CD", 1.090, 109.5, c3 - 120.0),
        ("KAQ.NZ", "KAQ.CG", "KAQ.CD", "KAQ.CE", 1.449, 111.2, c4),
        ("KAQ.HE2", "KAQ.CG", "KAQ.CD", "KAQ.CE", 1.090, 109.5, c4 + 120.0),
        ("KAQ.HE3", "KAQ.CG", "KAQ.CD", "KAQ.CE", 1.090, 109.5, c4 - 120.0),
        ("KAQ.C1", "KAQ.CD", "KAQ.CE", "KAQ.NZ", 1.335, 121.9, c5),
        ("KAQ.HZ", "KAQ.CD", "KAQ.CE", "KAQ.NZ", 1.010, 118.0, c5 + 180.0),
        ("KAQ.O1", "KAQ.CE", "KAQ.NZ", "KAQ.C1", 1.229, 122.9, 0.0),     # trans (Z) amide
        ("KAQ.C2", "KAQ.CE", "KAQ.NZ", "KAQ.C1", 1.522, 116.6, 180.0),
        ("KAQ.C3", "KAQ.NZ", "KAQ.C1", "KAQ.C2", 1.526, 111.1, 180.0),
        ("KAQ.H21", "KAQ.NZ", "KAQ.C1", "KAQ.C2", 1.090, 109.5, 60.0),
        ("KAQ.H22", "KAQ.NZ", "KAQ.C1", "KAQ.C2", 1.090, 109.5, -60.0),
        ("SMC.SG", "KAQ.C1", "KAQ.C2", "KAQ.C3", 1.810, 114.7, 180.0),
        ("KAQ.H31", "KAQ.C1", "KAQ.C2", "KAQ.C3", 1.090, 109.5, 60.0),
        ("KAQ.H32", "KAQ.C1", "KAQ.C2", "KAQ.C3", 1.090, 109.5, -60.0),
        ("SMC.CM", "KAQ.C2", "KAQ.C3", "SMC.SG", 1.810, 98.9, 180.0),
        ("SMC.HM1", "KAQ.C3", "SMC.SG", "SMC.CM", 1.090, 109.5, 180.0),
        ("SMC.HM2", "KAQ.C3", "SMC.SG", "SMC.CM", 1.090, 109.5, 60.0),
        ("SMC.HM3", "KAQ.C3", "SMC.SG", "SMC.CM", 1.090, 109.5, -60.0),
    ]
    for key, a, b, c, r, th, tor in Z:
        X[key] = place(X[a], X[b], X[c], r, th, tor)
    return [X["%s.%s" % (res, name)] for res, name, _el in MODEL_ATOMS]


CONFORMATIONS = {"alpha": (-60.0, -40.0), "beta": (-120.0, 130.0)}
PHI_ATOMS = [("ACE", "C"), ("KAQ", "N"), ("KAQ", "CA"), ("KAQ", "C")]
PSI_ATOMS = [("KAQ", "N"), ("KAQ", "CA"), ("KAQ", "C"), ("NME", "N")]


# =============================================================================
# 2. QM inputs (Gaussian, Psi4) for the two conformations
# =============================================================================
def pdb_atom_line(serial, name, resname, chain, resseq, xyz, element, record="ATOM"):
    nm = (" " + name.ljust(3)) if (len(name) < 4 and len(element) == 1) else name.ljust(4)
    return "%-6s%5d %4s %3s %1s%4d    %8.3f%8.3f%8.3f%6.2f%6.2f          %2s" % (
        record, serial, nm, resname, chain, resseq, xyz[0], xyz[1], xyz[2], 1.0, 0.0,
        element.rjust(2))


def write_model_pdb(path, coords):
    with open(path, "w") as f:
        f.write("REMARK   ACE-KAQ(S-CH3)-NME RESP model; SMC = S-methyl stand-in for Cys145\n")
        for i, ((res, name, el), xyz) in enumerate(zip(MODEL_ATOMS, coords)):
            f.write(pdb_atom_line(i + 1, name, res, "A", RESSEQ[res], xyz, el, "HETATM") + "\n")
        f.write("END\n")


def frozen_dihedrals():
    return [[model_index(*a) for a in PHI_ATOMS], [model_index(*a) for a in PSI_ATOMS]]


def write_gaussian(path, conf, phi, psi, coords, mem="4GB", nproc=8):
    chk = os.path.splitext(os.path.basename(path))[0] + ".chk"
    L = ["%%Chk=%s" % chk, "%%Mem=%s" % mem, "%%NProcShared=%d" % nproc,
         "#P HF/6-31G* Opt=(ModRedundant,MaxCycles=300) SCF=Tight NoSymm",
         "",
         "ACE-KAQ(S-CH3)-NME %s (phi %.0f psi %.0f frozen) HF/6-31G* optimisation" % (conf, phi, psi),
         "",
         "0 1"]
    for (_res, _name, el), xyz in zip(MODEL_ATOMS, coords):
        L.append("%-2s %14.8f %14.8f %14.8f" % (el, xyz[0], xyz[1], xyz[2]))
    L.append("")
    for d in frozen_dihedrals():
        L.append("D %d %d %d %d F" % tuple(d))
    L += ["", "--Link1--", "%%Chk=%s" % chk, "%%Mem=%s" % mem, "%%NProcShared=%d" % nproc,
          "#P HF/6-31G* SCF=Tight Pop=MK IOp(6/33=2,6/42=6) Geom=AllCheck Guess=Read NoSymm",
          "", "", ""]
    with open(path, "w") as f:
        f.write("\n".join(L))


PSI4_TEMPLATE = r'''#!/usr/bin/env python3
"""Psi4 alternative to kaq_@CONF@.gjf (run: python3 kaq_@CONF@_psi4.py).
HF/6-31G* optimisation with phi/psi frozen, then the HF/6-31G* electrostatic potential on
Merz-Kollman-type shells (1.4/1.6/1.8/2.0 x vdW radii, 6 points/A^2).
Writes kaq_@CONF@.esp (Amber RESP format, same atom order as the Gaussian route) and
kaq_@CONF@_opt.xyz (optimised geometry for kaq_param.py assemble --geom)."""
import math
import numpy as np
import psi4

psi4.set_memory("4 GB")
psi4.set_num_threads(4)
psi4.core.set_output_file("kaq_@CONF@_psi4.out", False)
mol = psi4.geometry("""
0 1
@GEOM@
units angstrom
symmetry c1
no_com
no_reorient
""")
psi4.set_options({"basis": "6-31g*", "scf_type": "pk", "reference": "rhf",
                  "e_convergence": 1e-8, "d_convergence": 1e-8,
                  "frozen_dihedral": "@FROZEN@", "geom_maxiter": 300})
psi4.optimize("scf", molecule=mol)
energy, wfn = psi4.energy("scf", molecule=mol, return_wfn=True)

B2A = psi4.constants.bohr2angstroms
xyz_b = np.array(mol.geometry())                 # bohr
xyz_a = xyz_b * B2A
sym = [mol.symbol(i).capitalize() for i in range(mol.natom())]
RAD = {"H": 1.20, "C": 1.50, "N": 1.50, "O": 1.40, "S": 1.75}   # Merz-Kollman radii (A)

def shell_points(center, r, density):
    n = max(1, int(density * 4.0 * math.pi * r * r))
    i = np.arange(n) + 0.5
    z = 1.0 - 2.0 * i / n
    rho = np.sqrt(1.0 - z * z)
    ang = math.pi * (3.0 - math.sqrt(5.0)) * np.arange(n)
    return center + r * np.column_stack((rho * np.cos(ang), rho * np.sin(ang), z))

pts = []
for scale in (1.4, 1.6, 1.8, 2.0):
    radii = np.array([RAD[s] * scale for s in sym])
    for k in range(len(sym)):
        p = shell_points(xyz_a[k], radii[k], 6.0)
        d = np.linalg.norm(p[:, None, :] - xyz_a[None, :, :], axis=2)
        keep = np.all(d >= radii[None, :] - 1e-6, axis=1)
        pts.append(p[keep])
pts = np.vstack(pts)
np.savetxt("grid.dat", pts, fmt="%18.10f")       # same units as the molecule (Angstrom)
psi4.oeprop(wfn, "GRID_ESP")
esp = np.loadtxt("grid_esp.dat")                  # Hartree/e
pts_b = pts / B2A
with open("kaq_@CONF@.esp", "w") as f:
    f.write("%5d%5d\n" % (len(sym), len(pts_b)))
    for x, y, z in xyz_b:
        f.write(" " * 17 + "%16.7E%16.7E%16.7E\n" % (x, y, z))
    for v, (x, y, z) in zip(esp, pts_b):
        f.write(" %16.7E%16.7E%16.7E%16.7E\n" % (v, x, y, z))
with open("kaq_@CONF@_opt.xyz", "w") as f:
    f.write("%d\nACE-KAQ(S-CH3)-NME @CONF@ HF/6-31G* E = %.8f\n" % (len(sym), energy))
    for s, (x, y, z) in zip(sym, xyz_a):
        f.write("%-2s %14.8f %14.8f %14.8f\n" % (s, x, y, z))
print("wrote kaq_@CONF@.esp with %d points" % len(pts_b))
'''


def write_psi4(path, conf, coords):
    geom = "\n".join("%-2s %14.8f %14.8f %14.8f" % (el, x[0], x[1], x[2])
                     for (_r, _n, el), x in zip(MODEL_ATOMS, coords))
    frozen = " ".join(str(i) for d in frozen_dihedrals() for i in d)
    txt = PSI4_TEMPLATE.replace("@CONF@", conf).replace("@GEOM@", geom).replace("@FROZEN@", frozen)
    with open(path, "w") as f:
        f.write(txt)


def cmd_build_model(args):
    for conf, (phi, psi) in CONFORMATIONS.items():
        xyz = build_model(phi, psi)
        write_model_pdb("kaq_%s.pdb" % conf, xyz)
        write_gaussian("kaq_%s.gjf" % conf, conf, phi, psi, xyz, args.mem, args.nproc)
        write_psi4("kaq_%s_psi4.py" % conf, conf, xyz)
        print("%-5s phi %6.1f psi %6.1f -> kaq_%s.gjf, kaq_%s_psi4.py, kaq_%s.pdb"
              % (conf, phi, psi, conf, conf, conf))
    print("Frozen dihedrals (1-based atom numbers): phi %s, psi %s" % tuple(
        " ".join(map(str, d)) for d in frozen_dihedrals()))


# =============================================================================
# 3. Two-stage, two-conformation RESP inputs (Amber "resp" program)
# =============================================================================
def _pairs_lines(pairs):
    """(imol, iatom) pairs in 16I5 format, 8 pairs per line."""
    out = []
    for k in range(0, len(pairs), 8):
        out.append("".join("%5d%5d" % p for p in pairs[k:k + 8]))
    return out


def resp_input(stage, nconf=2):
    nat = len(MODEL_ATOMS)
    L = ["KAQ: RESP stage %d, %d conformations (ACE-KAQ(S-CH3)-NME, HF/6-31G* MK ESP)"
         % (stage, nconf),
         " &cntrl", "  nmol = %d," % nconf, "  ihfree = 1,", "  ioutopt = 1,",
         "  iqopt = %d," % (1 if stage == 1 else 2),
         "  qwt = %.5f," % (0.0005 if stage == 1 else 0.001),
         " &end"]
    ivary = [0] * nat
    if stage == 2:
        ivary = [-1] * nat                         # freeze everything ...
        for c, hs in STAGE2_GROUPS:                # ... except the KAQ CH2 groups
            ic = model_index("KAQ", c)
            ih = [model_index("KAQ", h) for h in hs]
            ivary[ic - 1] = 0
            ivary[ih[0] - 1] = 0
            for j in ih[1:]:
                ivary[j - 1] = ih[0]               # H equivalenced to the first H
    for k in range(nconf):
        L.append("%10.5f" % 1.0)
        L.append("ACE-KAQ(S-CH3)-NME conformation %d (%s)" % (k + 1, list(CONFORMATIONS)[k]
                                                              if k < len(CONFORMATIONS) else ""))
        L.append("%5d%5d" % (0, nat))
        for (_res, _name, el), iv in zip(MODEL_ATOMS, ivary):
            L.append("%5d%5d" % (ZNUM[el], iv))
    if stage == 1:
        # charge constraints, molecule 1 only (molecule 2 follows through the
        # inter-molecular equivalencing below)
        for res, name, _el in MODEL_ATOMS:
            if (res, name) in FIXED:
                L.append("%5d%10.5f" % (1, FIXED[(res, name)]))
                L += _pairs_lines([(1, model_index(res, name))])
        grp = [(1, model_index(*a)) for a in METHYL_GROUP]
        L.append("%5d%10.5f" % (len(grp), METHYL_CHARGE))
        L += _pairs_lines(grp)
    L.append("")                                    # end of intra-molecular constraints
    for i in range(1, nat + 1):                     # same charge in every conformation
        L.append("%5d" % nconf)
        L += _pairs_lines([(k + 1, i) for k in range(nconf)])
    L += ["", "", ""]
    return "\n".join(L)


def cmd_resp_inputs(args):
    for stage in (1, 2):
        with open("resp%d.in" % stage, "w") as f:
            f.write(resp_input(stage, 2))
    print("wrote resp1.in (all free; caps, KAQ N/H/C/O and SG fixed; S-CH3 methyl = +0.1081)")
    print("wrote resp2.in (only the KAQ CH2 groups refitted, H's equivalenced)")
    print("run:  resp -O -i resp1.in -o resp1.out -p resp1.pch -t resp1.chg -e kaq_2conf.esp")
    print("      resp -O -i resp2.in -o resp2.out -p resp2.pch -q resp1.chg -t resp2.chg "
          "-e kaq_2conf.esp")


# =============================================================================
# 4. ff19SB as installed: atom types (from the libraries) and parameters
# =============================================================================
SPECIAL_TO_CT = {"C8": "CT", "2C": "CT", "3C": "CT", "CX": "CT", "XC": "CT"}
FRCMOD_KEYS = ("MASS", "BOND", "ANGL", "DIHE", "IMPR", "HBON", "NONB", "CMAP", "IPOL", "LJED")


def leap_dir(sub):
    return os.path.join(os.environ.get("AMBERHOME", ""), "dat", "leap", sub)


def default_leaprc():
    return os.path.join(leap_dir("cmd"), "leaprc.protein.ff19SB")


def _resolve(name, dirs):
    if os.path.isabs(name) and os.path.exists(name):
        return name
    for d in dirs:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    return None


def leaprc_files(leaprc):
    """Parameter files and libraries loaded by a leaprc, in load order."""
    parms, libs = [], []
    here = os.path.dirname(os.path.abspath(leaprc))
    with open(leaprc) as f:
        for line in f:
            s = line.split("#")[0]
            m = re.search(r"loadamberparams\s+(\S+)", s, re.I)
            if m:
                p = _resolve(m.group(1), [leap_dir("parm"), here, "."])
                (parms.append(p) if p else print("  warning: %s not found" % m.group(1)))
            m = re.search(r"loadoff\s+(\S+)", s, re.I)
            if m:
                p = _resolve(m.group(1), [leap_dir("lib"), here, "."])
                (libs.append(p) if p else print("  warning: %s not found" % m.group(1)))
    return parms, libs


def lib_atom_types(libs, resname):
    tag = "!entry.%s.unit.atoms table" % resname
    for lib in libs:
        with open(lib) as f:
            lines = f.read().splitlines()
        for i, l in enumerate(lines):
            if l.startswith(tag):
                types = {}
                for l2 in lines[i + 1:]:
                    if l2.startswith("!"):
                        break
                    m = re.match(r'\s*"([^"]+)"\s+"([^"]+)"', l2)
                    if m:
                        types[m.group(1)] = m.group(2)
                return types, lib
    return None, None


def ff19sb_setup(leaprc=None):
    """Return (LYS types, CYX types, parameter files) of the installed ff19SB."""
    leaprc = leaprc or default_leaprc()
    lys = cyx = None
    parms = []
    if os.path.exists(leaprc):
        parms, libs = leaprc_files(leaprc)
        lys, src = lib_atom_types(libs, "LYS")
        if lys:
            print("LYS atom types read from %s" % src)
        cyx, src = lib_atom_types(libs, "CYX")
    else:
        print("WARNING: %s not found (is AMBERHOME set?)" % leaprc)
    if not lys:
        print("WARNING: using built-in ff19SB LYS types %s" % LYS_FALLBACK)
        lys = dict(LYS_FALLBACK)
    if not cyx:
        print("WARNING: using built-in ff19SB CYX types")
        cyx = dict(CYX_FALLBACK)
    return lys, cyx, parms


def _nums(s):
    out = []
    for t in s.split():
        try:
            out.append(float(t))
        except ValueError:
            break
    return out


def _types(line, n):
    if len(line) < 3 * n - 1 or not line[0].isalnum():
        return None
    if any(line[3 * k + 2] != "-" for k in range(n - 1)):
        return None
    if len(line) > 3 * n - 1 and line[3 * n - 1] == "-":
        return None
    return tuple(line[3 * k:3 * k + 2].strip() for k in range(n))


def _canon(t):
    return min(tuple(t), tuple(reversed(t)))


class ParmSet:
    """Bond, angle and proper-torsion parameters of a list of Amber parameter files.
    Later files override earlier ones, as in tleap."""

    def __init__(self):
        self.bonds, self.angles, self.dihes = {}, {}, {}

    def load(self, path):
        lines = open(path).read().splitlines()
        is_frcmod = any(l[:4].upper() in FRCMOD_KEYS for l in lines[1:])
        src = os.path.basename(path)
        section = None
        dih_new = {}
        for l in lines[1:]:
            if is_frcmod:
                if l[:4].upper() in FRCMOD_KEYS:
                    section = l[:4].upper()
                    continue
                if not l.strip():
                    section = None
                    continue
                if section not in ("BOND", "ANGL", "DIHE"):
                    continue
            t4 = _types(l, 4)
            if t4 and (not is_frcmod or section == "DIHE"):
                v = _nums(l[11:])
                if len(v) >= 4:                       # proper (impropers have 3 numbers)
                    dih_new.setdefault(_canon(t4), []).append(
                        (int(round(v[0])), v[1], v[2], v[3]))
                continue
            t3 = _types(l, 3)
            if t3 and (not is_frcmod or section == "ANGL"):
                v = _nums(l[8:])
                if len(v) >= 2:
                    self.angles[_canon(t3)] = (v[0], v[1], src)
                continue
            t2 = _types(l, 2)
            if t2 and (not is_frcmod or section == "BOND"):
                v = _nums(l[5:])
                if len(v) >= 2:
                    self.bonds[_canon(t2)] = (v[0], v[1], src)
        for k, terms in dih_new.items():          # a re-definition replaces all terms
            self.dihes[k] = (terms, src)

    def bond(self, t):
        return self.bonds.get(_canon(t))

    def angle(self, t):
        return self.angles.get(_canon(t))

    def dihedral(self, t):
        """tleap order: explicit match first, then X-B-C-X."""
        k = _canon(t)
        if k in self.dihes:
            return k, self.dihes[k]
        g = _canon(("X", t[1], t[2], "X"))
        if g in self.dihes:
            return g, self.dihes[g]
        return None


def kaq_local_graph(kaq_types, lys, cyx):
    """KAQ + the atoms of its neighbours that enter KAQ bonds, angles and torsions."""
    T = {"KAQ." + a: kaq_types[a] for a in KAQ_ATOMS}
    T.update({"prev.C": lys["C"], "prev.O": lys["O"], "prev.CA": lys["CA"],
              "next.N": lys["N"], "next.H": lys["H"], "next.CA": lys["CA"]})
    for a in ("SG", "CB", "HB2", "HB3", "CA"):
        T["CYX." + a] = cyx.get(a, CYX_FALLBACK[a])
    E = [("KAQ." + a, "KAQ." + b) for a, b in KAQ_BONDS]
    E += [("prev.C", "KAQ.N"), ("prev.C", "prev.O"), ("prev.C", "prev.CA"),
          ("KAQ.C", "next.N"), ("next.N", "next.H"), ("next.N", "next.CA"),
          ("KAQ.C3", "CYX.SG"), ("CYX.SG", "CYX.CB"), ("CYX.CB", "CYX.HB2"),
          ("CYX.CB", "CYX.HB3"), ("CYX.CB", "CYX.CA")]
    return T, E


def enumerate_terms(edges):
    adj = {}
    for a, b in edges:
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    bonds = {_canon((a, b)) for a, b in edges}
    angles = set()
    for b, nb in adj.items():
        for a, c in combinations(sorted(nb), 2):
            angles.add(_canon((a, b, c)))
    dihes = set()
    for b, c in list(bonds) + [(y, x) for x, y in bonds]:
        for a in adj[b] - {c}:
            for d in adj[c] - {b, a}:
                dihes.add(_canon((a, b, c, d)))
    keep = lambda term: any(x.startswith("KAQ.") for x in term)
    return ([t for t in sorted(bonds) if keep(t)], [t for t in sorted(angles) if keep(t)],
            [t for t in sorted(dihes) if keep(t)])


def _analogues(types):
    """Type tuples to try: all special types -> CT first, then partial replacements."""
    idx = [i for i, t in enumerate(types) if t in SPECIAL_TO_CT]
    full = tuple(SPECIAL_TO_CT.get(t, t) for t in types)
    seen = [full]
    for n in range(len(idx) - 1, 0, -1):
        for combo in combinations(idx, n):
            t2 = tuple(SPECIAL_TO_CT[t] if i in combo else t for i, t in enumerate(types))
            if t2 not in seen:
                seen.append(t2)
    return seen if idx else []


def _fmt_types(t):
    return "-".join("%-2s" % x for x in t)


def missing_parameters(ps, kaq_types, lys, cyx):
    """Bonded terms of KAQ (incl. the link to CYX) absent from the parameter set,
    each with the value it would get if the special sp3-C types were CT."""
    T, E = kaq_local_graph(kaq_types, lys, cyx)
    bonds, angles, dihes = enumerate_terms(E)
    out = {"BOND": {}, "ANGL": {}, "DIHE": {}}
    unresolved = []
    for term in bonds:
        t = _canon(tuple(T[a] for a in term))
        if t in out["BOND"] or ps.bond(t):
            continue
        hit = next(((a, ps.bond(a)) for a in _analogues(t) if ps.bond(a)), None)
        if hit:
            k, r0, src = hit[1]
            out["BOND"][t] = "%s%10.2f%10.4f    KAQ: as %s (%s)" % (
                _fmt_types(t), k, r0, _fmt_types(hit[0]), src)
        else:
            unresolved.append(("bond", t, term))
    for term in angles:
        t = _canon(tuple(T[a] for a in term))
        if t in out["ANGL"] or ps.angle(t):
            continue
        hit = next(((a, ps.angle(a)) for a in _analogues(t) if ps.angle(a)), None)
        if hit:
            k, th, src = hit[1]
            out["ANGL"][t] = "%s%10.3f%10.3f    KAQ: as %s (%s)" % (
                _fmt_types(t), k, th, _fmt_types(hit[0]), src)
        else:
            unresolved.append(("angle", t, term))
    for term in dihes:
        t = _canon(tuple(T[a] for a in term))
        if t in out["DIHE"] or ps.dihedral(t):
            continue
        hit = next(((a, ps.dihedral(a)) for a in _analogues(t) if ps.dihedral(a)), None)
        if not hit:
            unresolved.append(("dihedral", t, term))
            continue
        key, (terms, src) = hit[1]
        lines = []
        for j, (idivf, pk, phase, pn) in enumerate(terms):
            # written as an explicit (non-wildcard) torsion: barrier per path = pk/idivf
            pn = -abs(pn) if j < len(terms) - 1 else abs(pn)
            lines.append("%s%4d%15.5f%15.3f%15.3f    KAQ: as %s (%s)" % (
                _fmt_types(t), 1, pk / idivf, phase, pn, _fmt_types(key), src))
        out["DIHE"][t] = "\n".join(lines)
    return out, unresolved


def write_frcmod(path, params, note):
    L = ["KAQ (acrylamide-Lys, Cys-adduct) terms missing from ff19SB; %s" % note, "MASS", "",
         "BOND"] + list(params["BOND"].values()) + ["", "ANGLE"] + \
        list(params["ANGL"].values()) + ["", "DIHE"] + list(params["DIHE"].values()) + \
        ["", "IMPROPER", "", "NONBON", "", ""]
    with open(path, "w") as f:
        f.write("\n".join(L))


# ------------------------------------------------------------------ assemble
def read_numbers(path):
    vals = []
    with open(path) as f:
        for line in f:
            for t in line.split():
                vals.append(float(t))
    return vals


def read_geometry(path):
    """45 model coordinates from a Gaussian log (last orientation block), xyz or pdb."""
    if not path or not os.path.exists(path):
        return None
    lines = open(path).read().splitlines()
    xyz = []
    if path.endswith((".log", ".out")):
        starts = [i for i, l in enumerate(lines)
                  if "Input orientation:" in l or "Standard orientation:" in l]
        if not starts:
            return None
        for l in lines[starts[-1] + 5:]:
            if l.strip().startswith("---"):
                break
            p = l.split()
            xyz.append([float(p[3]), float(p[4]), float(p[5])])
    elif path.endswith(".xyz"):
        n = int(lines[0].split()[0])
        xyz = [[float(v) for v in l.split()[1:4]] for l in lines[2:2 + n]]
    else:
        xyz = [[float(l[30:38]), float(l[38:46]), float(l[46:54])]
               for l in lines if l.startswith(("ATOM", "HETATM"))]
    return xyz if len(xyz) == len(MODEL_ATOMS) else None


def write_kaq_mol2(path, xyz, types, charges):
    ser = {n: i + 1 for i, n in enumerate(KAQ_ATOMS)}
    L = ["@<TRIPOS>MOLECULE", "KAQ",
         "%5d %5d %5d %5d %5d" % (len(KAQ_ATOMS), len(KAQ_BONDS), 1, 0, 0),
         "SMALL", "USER_CHARGES", "", "@<TRIPOS>ATOM"]
    for n in KAQ_ATOMS:
        x, y, z = xyz[model_index("KAQ", n) - 1]
        L.append("%7d %-4s %10.4f %10.4f %10.4f %-4s %4d %-4s %10.6f"
                 % (ser[n], n, x, y, z, types[n], 1, "KAQ", charges[n]))
    L.append("@<TRIPOS>BOND")
    for k, (a, b) in enumerate(KAQ_BONDS):
        L.append("%6d %5d %5d %s" % (k + 1, ser[a], ser[b],
                                     "2" if (a, b) in (("C", "O"), ("C1", "O1")) else "1"))
    L += ["@<TRIPOS>SUBSTRUCTURE",
          "     1 KAQ         1 RESIDUE           4 A     KAQ     2 ****  ****    0 ROOT", ""]
    with open(path, "w") as f:
        f.write("\n".join(L))


def cmd_assemble(args):
    nat = len(MODEL_ATOMS)
    q = read_numbers(args.charges)
    if len(q) < nat:
        sys.exit("ERROR: %s has %d charges, expected >= %d" % (args.charges, len(q), nat))
    q1 = q[:nat]
    if len(q) >= 2 * nat:
        dev = max(abs(a - b) for a, b in zip(q1, q[nat:2 * nat]))
        print("max charge difference between the two conformations: %.6f" % dev)
    bad = [(k, q1[model_index(*k) - 1], v) for k, v in FIXED.items()
           if abs(q1[model_index(*k) - 1] - v) > 2e-4]
    for k, got, want in bad:
        print("WARNING: %s:%s = %.4f, expected fixed %.4f" % (k[0], k[1], got, want))
    print("S-CH3 cap: SG %.4f, methyl %.4f (target -0.1081 / +0.1081)" % (
        q1[model_index("SMC", "SG") - 1], sum(q1[model_index(*a) - 1] for a in METHYL_GROUP)))
    raw = {n: q1[model_index("KAQ", n) - 1] for n in KAQ_ATOMS}
    print("KAQ charge from RESP: %.6f" % sum(raw.values()))
    if abs(sum(raw.values())) > 2e-3:
        print("WARNING: KAQ is not neutral - check the RESP constraints/output")
    chg = {n: round(v, 4) for n, v in raw.items()}
    chg["CA"] = round(chg["CA"] - sum(chg.values()), 4)     # rounding residue -> CA
    lys, cyx, parms = ff19sb_setup(args.leaprc)
    types = {n: (KAQ_TYPES[n] or lys[n]) for n in KAQ_ATOMS}
    xyz = read_geometry(args.geom)
    if xyz is None:
        print("NOTE: no usable --geom; template coordinates from the built alpha model")
        xyz = build_model(*CONFORMATIONS["alpha"])
    write_kaq_mol2(args.mol2, xyz, types, chg)
    print("\n%-4s %-4s %9s" % ("atom", "type", "charge"))
    for n in KAQ_ATOMS:
        print("%-4s %-4s %9.4f" % (n, types[n], chg[n]))
    print("sum  %14.4f  -> %s" % (sum(chg.values()), args.mol2))
    # missing bonded parameters
    ps = ParmSet()
    for p in parms:
        ps.load(p)
    if parms:
        params, unresolved = missing_parameters(ps, types, lys, cyx)
        note = "checked against " + ", ".join(os.path.basename(p) for p in parms)
    else:   # no installation found: CE-NZ terms with parm99 CT values
        ce = types["CE"]
        params = {"BOND": {}, "ANGL": {}, "DIHE": {}}
        unresolved = []
        if ce != "CT":
            params["BOND"]["b"] = "%s-N     337.00    1.4490    KAQ: as CT-N" % ("%-2s" % ce)
            for t, k, th in (((types["CD"], ce, "N"), 80.0, 111.2), (("H1", ce, "N"), 50.0, 109.5),
                             ((ce, "N", "C"), 50.0, 121.9), ((ce, "N", "H"), 50.0, 118.04)):
                params["ANGL"][t] = "%s%10.3f%10.3f    KAQ: parm99 CT analogue" % (
                    _fmt_types(t), k, th)
            for t in ((types["CD"], ce, "N", "C"), (types["CD"], ce, "N", "H"),
                      ("H1", ce, "N", "C"), ("H1", ce, "N", "H")):
                params["DIHE"][t] = "%s%4d%15.5f%15.3f%15.3f    KAQ: as X -CT-N -X" % (
                    _fmt_types(t), 1, 0.0, 0.0, 2.0)
        note = "NOT checked (ff19SB files not found) - verify with tleap"
    write_frcmod(args.frcmod, params, note)
    n = sum(len(v) for v in params.values())
    print("\n%d missing bonded term(s) written to %s:" % (n, args.frcmod))
    for sec in ("BOND", "ANGL", "DIHE"):
        for v in params[sec].values():
            print("   " + v.replace("\n", "\n   "))
    for kind, t, term in unresolved:
        print("UNRESOLVED %s %s (%s): add it to %s by hand" % (kind, "-".join(t),
                                                               " ".join(term), args.frcmod))
    if unresolved:
        sys.exit(1)


# =============================================================================
# 5. CMAP: ff19SB backbone CMAPs are residue specific (selected by residue name),
#    so a new residue gets no CMAP unless it is listed.  KAQ is given Lys' map.
# =============================================================================
def cmap_blocks(lines):
    """[(start, end, residue_names, reslist_line_index)] for every CMAP block."""
    starts = [i for i, l in enumerate(lines) if l.strip().upper().startswith("%FLAG CMAP_COUNT")]
    if not starts:
        starts = [i for i, l in enumerate(lines)
                  if l.strip().upper().startswith("%FLAG CMAP_TITLE")]
    blocks = []
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else len(lines)
        in_par, end = False, e
        for j in range(s, e):                       # stop after the parameter values
            u = lines[j].strip().upper()
            if u.startswith("%FLAG CMAP_PARAMETER"):
                in_par = True
                continue
            if in_par and (not u or not re.match(r"^[-+0-9.]", u)):
                end = j
                break
        r = next((j for j in range(s, end)
                  if lines[j].strip().upper().startswith("%FLAG CMAP_RESLIST")), None)
        names = []
        if r is not None:
            for j in range(r + 1, end):
                if lines[j].strip().startswith("%"):
                    break
                names += lines[j].split()
        blocks.append((s, end, names, r))
    return blocks


def cmd_cmap(args):
    src = args.frcmod or _resolve("frcmod.ff19SB", [leap_dir("parm")])
    if not src or not os.path.exists(src):
        sys.exit("ERROR: frcmod.ff19SB not found - set AMBERHOME or use --frcmod")
    lines = open(src).read().splitlines()
    blocks = cmap_blocks(lines)
    hit = [b for b in blocks if args.donor in b[2]]
    if not hit:
        sys.exit("ERROR: no CMAP block listing %s in %s" % (args.donor, src))
    s, e, names, r = hit[0]
    print("%s: %d CMAP blocks; using the one for %s (residue list: %s)"
          % (src, len(blocks), args.donor, " ".join(names)))
    if args.mode == "frcmod":
        blk = []
        j = s
        while j < e:
            l, u = lines[j], lines[j].strip().upper()
            if u.startswith("%FLAG CMAP_COUNT"):
                blk.append(re.sub(r"\d+\s*$", "1", l.rstrip()))
            elif u.startswith("%FLAG CMAP_TITLE"):
                blk.append(re.sub(r"(%FLAG\s+CMAP_TITLE\s*).*$", r"\g<1>" + args.resname, l, flags=re.I))
            elif u.startswith("%FLAG CMAP_RESLIST"):
                blk.append(re.sub(r"\d+\s*$", "1", l.rstrip()))
                blk.append(args.resname)
                j += 1
                while j < e and not lines[j].strip().startswith("%"):
                    j += 1                                  # drop the donor's names
                continue
            else:
                blk.append(l)
            j += 1
        # section keyword used in front of the CMAP blocks of the source file (e.g. "CMAP")
        k = blocks[0][0] - 1
        while k > 0 and not lines[k].strip():
            k -= 1
        head = [lines[k].rstrip()] if (k > 0 and re.match(r"^\s*CMAP\b", lines[k], re.I)
                                       and not lines[k].strip().startswith("%")) else []
        if not head:
            print("NOTE: no 'CMAP' keyword line found before the CMAP blocks of %s; the block is "
                  "written as it appears there" % src)
        out = ["%s CMAP = ff19SB %s CMAP (copied from %s by kaq_param.py)"
               % (args.resname, args.donor, os.path.basename(src))] + head + blk + [""]
        with open(args.output, "w") as f:
            f.write("\n".join(out) + "\n")
        print("wrote %s (load it after leaprc.protein.ff19SB)" % args.output)
    else:   # --mode leaprc: patched copy of frcmod.ff19SB + a leaprc that loads it
        new = list(lines)
        m = re.search(r"(\d+)\s*$", new[r])
        new[r] = new[r][:m.start(1)] + str(int(m.group(1)) + 1) + new[r][m.end(1):]
        if r + 1 >= len(new) or new[r + 1].strip().startswith("%"):
            new.insert(r + 1, args.resname)
        else:
            last = r + 1
            while last + 1 < e and not new[last + 1].strip().startswith("%"):
                last += 1
            new[last] = new[last].rstrip() + " " + args.resname
        with open("frcmod.ff19SB_%s" % args.resname, "w") as f:
            f.write("\n".join(new) + "\n")
        rc = args.leaprc or default_leaprc()
        txt = open(rc).read()
        txt2 = re.sub(r"(loadamberparams\s+)frcmod\.ff19SB\b", r"\g<1>frcmod.ff19SB_%s" % args.resname,
                      txt, flags=re.I)
        if txt2 == txt:
            sys.exit("ERROR: could not find 'loadamberparams frcmod.ff19SB' in %s" % rc)
        with open("leaprc.protein.ff19SB_%s" % args.resname, "w") as f:
            f.write(txt2)
        print("wrote frcmod.ff19SB_%s and leaprc.protein.ff19SB_%s: in the .leap files use "
              "'source leaprc.protein.ff19SB_%s' and drop 'loadamberparams frcmod.KAQ_cmap'"
              % ((args.resname,) * 3))


# =============================================================================
# 6. complex.pdb -> complex_amber.pdb (input of build_system.leap)
# =============================================================================
WATER = {"HOH", "WAT", "TIP3", "SOL", "DOD", "H2O"}


def is_hydrogen(line):
    el = line[76:78].strip().upper()
    if el:
        return el in ("H", "D")
    s = line[12:16].strip().upper()
    return s.startswith("H") or (len(s) > 1 and s[0].isdigit() and s[1] == "H")


def cmd_prep_pdb(args):
    residues, order, seen_alt = {}, [], {}
    n_h = n_wat = 0
    for raw in open(args.pdb):
        if raw[:6].strip() not in ("ATOM", "HETATM"):
            continue
        line = raw.rstrip("\n").ljust(80)
        akey = (line[21], line[22:27], line[12:16])
        if line[16] != " ":                          # alternate locations: keep the first
            if seen_alt.setdefault(akey, line[16]) != line[16]:
                continue
        if is_hydrogen(line):
            n_h += 1
            continue
        resn = line[17:20].strip()
        if resn in WATER:
            n_wat += 1
            continue
        rkey = (line[21], int(line[22:26]), line[26])
        if rkey not in residues:
            residues[rkey] = {"resn": resn, "atoms": []}
            order.append(rkey)
        residues[rkey]["atoms"].append(line)
    chains = []
    for c, _i, _ic in order:
        if c not in chains:
            chains.append(c)
    new_order = [k for c in chains for k in sorted([k for k in order if k[0] == c],
                                                   key=lambda k: (k[1], k[2]))]
    if new_order != order:
        print("NOTE: residues re-ordered by residue number within each chain")
    order = new_order
    print("%d hydrogens and %d water atoms removed" % (n_h, n_wat))

    def atom_xyz(rkey, name):
        for l in residues[rkey]["atoms"]:
            if l[12:16].strip() == name:
                return [float(l[30:38]), float(l[38:46]), float(l[46:54])]
        return None

    for c in chains:
        nums = [k[1] for k in order if k[0] == c]
        gaps = [(a, b) for a, b in zip(nums, nums[1:]) if b - a > 1]
        print("chain %s: residues %d-%d (%d residues)%s" % (
            c, nums[0], nums[-1], len(nums), ("  GAPS: %s" % gaps) if gaps else ""))
    cys = (args.cys_chain, args.cys_resi, " ")
    if cys not in residues or residues[cys]["resn"] not in ("CYS", "CYX", "CYM"):
        sys.exit("ERROR: no CYS %s%d in %s" % (args.cys_chain, args.cys_resi, args.pdb))
    kaq = [k for k in order if residues[k]["resn"] == args.kaq_name]
    if len(kaq) != 1:
        sys.exit("ERROR: expected one %s residue, found %d" % (args.kaq_name, len(kaq)))
    kaq = kaq[0]
    names = {l[12:16].strip() for l in residues[kaq]["atoms"]}
    missing = [a for a in KAQ_HEAVY if a not in names]
    extra = sorted(names - set(KAQ_HEAVY))
    print("%s %s%d heavy atoms: %s" % (args.kaq_name, kaq[0], kaq[1], " ".join(sorted(names))))
    if missing or extra:
        print("WARNING: KAQ atom names differ from the template (missing %s, extra %s); "
              "rename them in %s or tleap will not match them" % (missing, extra, args.pdb))
    sg, c3 = atom_xyz(cys, "SG"), atom_xyz(kaq, "C3")
    if sg and c3:
        d = dist(sg, c3)
        print("SG(%s%d)-C3(%s%d) = %.2f A %s" % (cys[0], cys[1], kaq[0], kaq[1], d,
                                                 "OK" if d < 2.1 else "<-- NOT BONDED?"))
    residues[cys]["resn"] = "CYX"
    # other disulfides
    cyss = [k for k in order if residues[k]["resn"] in ("CYS", "CYX") and k != cys
            and atom_xyz(k, "SG")]
    ss = [(a, b) for a, b in combinations(cyss, 2)
          if dist(atom_xyz(a, "SG"), atom_xyz(b, "SG")) < 2.5]
    for a, b in ss:
        residues[a]["resn"] = residues[b]["resn"] = "CYX"
    seq = {k: i + 1 for i, k in enumerate(order)}           # tleap residue numbers
    with open(args.output, "w") as f:
        serial = 0
        for i, k in enumerate(order):
            for l in residues[k]["atoms"]:
                serial += 1
                f.write("ATOM  %5d %4s %3s%s\n" % (serial, l[12:16], residues[k]["resn"].rjust(3),
                                                  l[20:80].rstrip()))
            if i + 1 == len(order) or order[i + 1][0] != k[0]:
                f.write("TER\n")
        f.write("END\n")
    with open(args.ss_out, "w") as f:
        f.write("# disulfide bonds found by kaq_param.py prep-pdb (sourced by build_system.leap)\n")
        for a, b in ss:
            f.write("bond mol.%d.SG mol.%d.SG\n" % (seq[a], seq[b]))
    his = ["%s%d" % (k[0], k[1]) for k in order if residues[k]["resn"] in ("HIS", "HID", "HIE", "HIP")]
    print("wrote %s; %d disulfide(s) -> %s" % (args.output, len(ss), args.ss_out))
    if his:
        print("histidines (tleap default HIS = HIE; rename to HID/HIP where needed): " + " ".join(his))
    bond = "bond mol.%d.SG mol.%d.C3" % (seq[cys], seq[kaq])
    print("tleap residue numbers: CYX %s%d -> %d, KAQ %s%d -> %d   =>   %s"
          % (cys[0], cys[1], seq[cys], kaq[0], kaq[1], seq[kaq], bond))
    if (seq[cys], seq[kaq]) != (args.expect_cys, args.expect_kaq):
        print("ERROR: build_system.leap uses 'bond mol.%d.SG mol.%d.C3' - change it to '%s'"
              % (args.expect_cys, args.expect_kaq, bond))
        sys.exit(1)
    print("matches build_system.leap")


# =============================================================================
# 7. prmtop checks
# =============================================================================
def read_prmtop(path):
    data, fmt, cur = {}, {}, None
    with open(path) as f:
        for line in f:
            if line.startswith("%FLAG"):
                cur = line.split()[1]
                data[cur] = []
                continue
            if line.startswith("%FORMAT"):
                m = re.search(r"\((\d+)([aAIiEeFf])(\d+)", line)
                fmt[cur] = (m.group(2).upper(), int(m.group(3)))
                continue
            if line.startswith("%") or cur is None:
                continue
            typ, w = fmt[cur]
            s = line.rstrip("\n")
            for i in range((len(s.rstrip()) + w - 1) // w):
                tok = s[i * w:(i + 1) * w]
                if typ == "A":
                    data[cur].append(tok.strip())
                elif tok.strip():
                    data[cur].append(int(tok) if typ == "I" else float(tok))
    return data


def cmd_check_prmtop(args):
    d = read_prmtop(args.prmtop)
    names, labels, ptr = d["ATOM_NAME"], d["RESIDUE_LABEL"], d["RESIDUE_POINTER"]
    nat = len(names)
    q = [c / 18.2223 for c in d["CHARGE"]]
    types = d.get("AMBER_ATOM_TYPE", ["?"] * nat)
    resof = [0] * nat
    for r in range(len(labels)):
        for i in range(ptr[r] - 1, ptr[r + 1] - 1 if r + 1 < len(ptr) else nat):
            resof[i] = r
    bonds = set()
    for key in ("BONDS_INC_HYDROGEN", "BONDS_WITHOUT_HYDROGEN"):
        v = d.get(key, [])
        for k in range(0, len(v) - 2, 3):
            a, b = v[k] // 3, v[k + 1] // 3
            bonds.add((min(a, b), max(a, b)))
    nbr = {}
    for a, b in bonds:
        nbr.setdefault(a, set()).add(b)
        nbr.setdefault(b, set()).add(a)
    cm = d.get("CMAP_INDEX") or d.get("CHARMM_CMAP_INDEX") or []
    cmaps = [cm[k:k + 6] for k in range(0, len(cm) - 5, 6)]
    cmap_res = {resof[c[2] - 1] for c in cmaps if 0 < c[2] <= nat}
    problems = []
    tot = sum(q)
    print("%s: %d atoms, %d residues, total charge %+.4f" % (args.prmtop, nat, len(labels), tot))
    if abs(tot - round(tot)) > 1e-3 or (args.neutral and abs(tot) > 1e-3):
        problems.append("total charge %+.4f" % tot)
    count = {}
    for l in labels:
        count[l] = count.get(l, 0) + 1
    print("water residues: %d   ions: %s" % (count.get("WAT", 0) + count.get("OPC", 0), ", ".join(
        "%s %d" % (k, v) for k, v in sorted(count.items()) if k.rstrip("+-") in ("Na", "Cl", "K"))))
    print("CMAP terms: %d" % len(cmaps))

    def ratoms(r):
        return [i for i in range(nat) if resof[i] == r]

    kaqs = [r for r, l in enumerate(labels) if l == "KAQ"]
    if not kaqs:
        problems.append("no KAQ residue")
    for r in kaqs:
        at = ratoms(r)
        qk = sum(q[i] for i in at)
        print("KAQ residue %d: %d atoms, charge %+.4f, CMAP %s" % (
            r + 1, len(at), qk, "yes" if r in cmap_res else "NO"))
        if abs(qk) > 1e-3:
            problems.append("KAQ charge %+.4f" % qk)
        if r not in cmap_res:
            problems.append("KAQ has no CMAP term")
        c3 = [i for i in at if names[i] == "C3"]
        link = [j for i in c3 for j in nbr.get(i, ()) if names[j] == "SG"]
        if link:
            j = link[0]
            cr = resof[j]
            hg = [i for i in ratoms(cr) if names[i] == "HG"]
            print("  C3 bonded to %s %d SG (type %s)%s" % (labels[cr], cr + 1, types[j],
                                                         "  WARNING: residue still has HG" if hg else ""))
            if labels[cr] != "CYX" or hg:
                problems.append("C3 is bonded to %s %d" % (labels[cr], cr + 1))
        else:
            problems.append("KAQ C3 is not bonded to any SG")
    # internal amino-acid residues (N and C bonded to other residues) without CMAP
    nocmap = []
    for r, l in enumerate(labels):
        at = {names[i]: i for i in ratoms(r)}
        if not all(x in at for x in ("N", "CA", "C")):
            continue
        prev = any(resof[j] != r and names[j] == "C" for j in nbr.get(at["N"], ()))
        nxt = any(resof[j] != r and names[j] == "N" for j in nbr.get(at["C"], ()))
        if prev and nxt and r not in cmap_res:
            nocmap.append("%s%d" % (l, r + 1))
    if nocmap:
        print("NOTE: internal residues without a CMAP term: " + " ".join(nocmap))
    if problems:
        print("PROBLEMS: " + "; ".join(problems))
        sys.exit(1)
    print("all checks passed")


# =============================================================================
# 8. command line
# =============================================================================
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("prep-pdb", help="clean complex.pdb for tleap")
    p.add_argument("pdb", nargs="?", default="complex.pdb")
    p.add_argument("-o", "--output", default="complex_amber.pdb")
    p.add_argument("--ss-out", default="disulfides.leap")
    p.add_argument("--cys-chain", default="A")
    p.add_argument("--cys-resi", type=int, default=145)
    p.add_argument("--kaq-name", default="KAQ")
    p.add_argument("--expect-cys", type=int, default=124, help="CYX number used in build_system.leap")
    p.add_argument("--expect-kaq", type=int, default=319, help="KAQ number used in build_system.leap")
    p.set_defaults(func=cmd_prep_pdb)

    p = sub.add_parser("build-model", help="RESP model compound + Gaussian/Psi4 inputs")
    p.add_argument("--mem", default="4GB")
    p.add_argument("--nproc", type=int, default=8)
    p.set_defaults(func=cmd_build_model)

    p = sub.add_parser("resp-inputs", help="write resp1.in and resp2.in")
    p.set_defaults(func=cmd_resp_inputs)

    p = sub.add_parser("cmap", help="give KAQ the ff19SB LYS CMAP")
    p.add_argument("--frcmod", help="frcmod.ff19SB (default: from $AMBERHOME)")
    p.add_argument("--leaprc", help="leaprc.protein.ff19SB (only for --mode leaprc)")
    p.add_argument("--donor", default="LYS")
    p.add_argument("--resname", default="KAQ")
    p.add_argument("--mode", choices=("frcmod", "leaprc"), default="frcmod")
    p.add_argument("-o", "--output", default="frcmod.KAQ_cmap")
    p.set_defaults(func=cmd_cmap)

    p = sub.add_parser("assemble", help="RESP charges + ff19SB types -> KAQ.mol2, frcmod.KAQ")
    p.add_argument("--charges", default="resp2.chg", help="qout of RESP stage 2")
    p.add_argument("--geom", default="kaq_alpha.log",
                   help="optimised model geometry: Gaussian log, xyz or pdb (45 atoms)")
    p.add_argument("--leaprc", help="leaprc.protein.ff19SB (default: from $AMBERHOME)")
    p.add_argument("--mol2", default="KAQ.mol2")
    p.add_argument("--frcmod", default="frcmod.KAQ")
    p.set_defaults(func=cmd_assemble)

    p = sub.add_parser("check-prmtop", help="sanity checks on a prmtop")
    p.add_argument("prmtop")
    p.add_argument("--no-neutral", dest="neutral", action="store_false",
                   help="do not require a total charge of zero")
    p.set_defaults(func=cmd_check_prmtop)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
