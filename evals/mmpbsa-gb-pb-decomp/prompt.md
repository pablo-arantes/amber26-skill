---
tags: [amber-md]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

I have a 200 ns protein–ligand production run (prod.nc, one frame every 10 ps) with the solvated topology complex_solv.parm7: OPC water, Na+/Cl-, ligand residue LIG. Write me an MMPBSA.py input that does both GB (OBC2 model) and PB at 150 mM salt on the last 100 ns, one frame every 100 ps, with per-residue decomposition that adds the 1-4 electrostatic and vdW terms to EEL and VDW. Also give me the ante-MMPBSA.py command to make the dry complex, receptor and ligand topologies with the right radii, and the MMPBSA.py command line.
