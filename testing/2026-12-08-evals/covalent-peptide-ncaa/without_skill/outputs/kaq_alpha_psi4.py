#!/usr/bin/env python3
"""Psi4 alternative to kaq_alpha.gjf (run: python3 kaq_alpha_psi4.py).
HF/6-31G* optimisation with phi/psi frozen, then the HF/6-31G* electrostatic potential on
Merz-Kollman-type shells (1.4/1.6/1.8/2.0 x vdW radii, 6 points/A^2).
Writes kaq_alpha.esp (Amber RESP format, same atom order as the Gaussian route) and
kaq_alpha_opt.xyz (optimised geometry for kaq_param.py assemble --geom)."""
import math
import numpy as np
import psi4

psi4.set_memory("4 GB")
psi4.set_num_threads(4)
psi4.core.set_output_file("kaq_alpha_psi4.out", False)
mol = psi4.geometry("""
0 1
C      0.00000000     0.00000000     0.00000000
H     -0.36384948     1.02747923     0.00000000
H     -0.36384948    -0.51373961     0.88982311
H     -0.36384948    -0.51373961    -0.88982311
C      1.52200000     0.00000000     0.00000000
O      2.14391550     1.06002930     0.00000000
N      2.11975838    -1.19369591     0.00000000
H      1.56083292    -2.03494636     0.00000000
C      3.56256347    -1.32754089     0.00000000
H      3.97231181    -0.84960666     0.88982311
C      3.97806313    -2.79588555     0.00000000
H      3.51006065    -3.30645312    -0.84166171
H      5.06202900    -2.86729034    -0.08955072
C      3.58016210    -3.55353164     1.26345683
H      4.04851313    -3.08705075     2.13014183
H      2.49654477    -3.52621353     1.37803084
C      4.02233427    -5.01281930     1.20313010
H      3.55439104    -5.49972129     0.34752763
H      5.10635940    -5.06055852     1.09963862
C      3.62443324    -5.77046539     2.46658693
H      4.09278427    -5.30398450     3.33327193
H      2.54081591    -5.74314728     2.58116094
N      4.04728040    -7.15490964     2.40243546
H      4.53599922    -7.46353887     1.57418314
C      3.80788547    -8.01248108     3.39716471
O      3.21830295    -7.69259118     4.42697241
C      4.30536867    -9.43768947     3.20280549
H      5.38740030    -9.43064035     3.07143628
H      3.83543194    -9.86980313     2.31932529
C      3.96638304   -10.30731874     4.41007914
H      2.88554793   -10.33157820     4.54902858
H      4.43751629    -9.89241542     5.30113957
C      4.17371716    -0.67120986    -1.22971734
O      5.21879747    -0.03097531    -1.13835073
S      4.51543995   -12.02722321     4.28137350
C      3.91365150   -12.63344635     5.87713168
H      4.16165506   -13.68965388     5.98210735
H      2.83220664   -12.50772008     5.92976164
H      4.38417500   -12.06855730     6.68187264
N      3.51810095    -0.83239924    -2.38141625
H      2.66246638    -1.36868420    -2.40111194
C      3.99702875    -0.25719594    -3.62212989
H      3.31154535    -0.51276791    -4.43014937
H      4.98746072    -0.65235731    -3.84794396
H      4.05286202     0.82684467    -3.52294024
units angstrom
symmetry c1
no_com
no_reorient
""")
psi4.set_options({"basis": "6-31g*", "scf_type": "pk", "reference": "rhf",
                  "e_convergence": 1e-8, "d_convergence": 1e-8,
                  "frozen_dihedral": "5 7 9 33 7 9 33 40", "geom_maxiter": 300})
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
with open("kaq_alpha.esp", "w") as f:
    f.write("%5d%5d\n" % (len(sym), len(pts_b)))
    for x, y, z in xyz_b:
        f.write(" " * 17 + "%16.7E%16.7E%16.7E\n" % (x, y, z))
    for v, (x, y, z) in zip(esp, pts_b):
        f.write(" %16.7E%16.7E%16.7E%16.7E\n" % (v, x, y, z))
with open("kaq_alpha_opt.xyz", "w") as f:
    f.write("%d\nACE-KAQ(S-CH3)-NME alpha HF/6-31G* E = %.8f\n" % (len(sym), energy))
    for s, (x, y, z) in zip(sym, xyz_a):
        f.write("%-2s %14.8f %14.8f %14.8f\n" % (s, x, y, z))
print("wrote kaq_alpha.esp with %d points" % len(pts_b))
