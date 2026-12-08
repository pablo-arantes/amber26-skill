#!/usr/bin/env python3
"""Psi4 alternative to kaq_beta.gjf (run: python3 kaq_beta_psi4.py).
HF/6-31G* optimisation with phi/psi frozen, then the HF/6-31G* electrostatic potential on
Merz-Kollman-type shells (1.4/1.6/1.8/2.0 x vdW radii, 6 points/A^2).
Writes kaq_beta.esp (Amber RESP format, same atom order as the Gaussian route) and
kaq_beta_opt.xyz (optimised geometry for kaq_param.py assemble --geom)."""
import math
import numpy as np
import psi4

psi4.set_memory("4 GB")
psi4.set_num_threads(4)
psi4.core.set_output_file("kaq_beta_psi4.out", False)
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
H      4.01976624    -0.33806344    -0.00000000
C      4.04381653    -2.08708534     1.23294919
H      3.53396157    -3.04880903     1.28983043
H      5.11927815    -2.25016324     1.16303567
C      3.78352610    -1.36133429     2.54984338
H      4.29775732    -0.40027990     2.54346286
H      2.71244073    -1.19892568     2.67025761
C      4.28609552    -2.16955934     3.74268546
H      3.77409603    -3.13137343     3.77218421
H      5.35941262    -2.33272765     3.64538946
C      4.02580509    -1.44380828     5.05957965
H      4.54003631    -0.48275390     5.05319913
H      2.95471972    -1.28139968     5.17999388
N      4.50538409    -2.21670178     6.18751609
H      4.93995488    -3.10902911     6.00043279
C      4.38602196    -1.78035899     7.44353466
O      3.86662339    -0.70390896     7.72975395
C      4.93137725    -2.68952193     8.53554855
H      5.99795966    -2.84901027     8.37722791
H      4.41264308    -3.64765605     8.50402267
C      4.73040634    -2.07139764     9.91620385
H      3.66641319    -1.91410631    10.09305975
H      5.25172978    -1.11546053     9.96626500
C      4.04255506    -2.08509440    -1.22971734
O      3.52942825    -3.15827829    -1.53861573
S      5.34591973    -3.07492302    11.29104205
C      4.90223062    -1.97688709    12.65982146
H      5.20614641    -2.43037903    13.60326210
H      3.82382764    -1.81837026    12.66423028
H      5.40914423    -1.01972448    12.53743553
N      5.02976475    -1.52269349    -1.93067900
H      5.41637296    -0.63846805    -1.63272015
C      5.57433564    -2.14440830    -3.12085303
H      6.36568958    -1.51626260    -3.52986637
H      4.78497235    -2.26286109    -3.86312961
H      5.98257654    -3.12244617    -2.86613495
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
with open("kaq_beta.esp", "w") as f:
    f.write("%5d%5d\n" % (len(sym), len(pts_b)))
    for x, y, z in xyz_b:
        f.write(" " * 17 + "%16.7E%16.7E%16.7E\n" % (x, y, z))
    for v, (x, y, z) in zip(esp, pts_b):
        f.write(" %16.7E%16.7E%16.7E%16.7E\n" % (v, x, y, z))
with open("kaq_beta_opt.xyz", "w") as f:
    f.write("%d\nACE-KAQ(S-CH3)-NME beta HF/6-31G* E = %.8f\n" % (len(sym), energy))
    for s, (x, y, z) in zip(sym, xyz_a):
        f.write("%-2s %14.8f %14.8f %14.8f\n" % (s, x, y, z))
print("wrote kaq_beta.esp with %d points" % len(pts_b))
