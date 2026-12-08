---
tags: [amber-md]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

I'm setting up MD for a covalent protein–peptide complex with AmberTools 26 and pmemd.cuda. complex.pdb has the protein as chain A (residues 22–331 in the PDB numbering, no gaps) followed by a 14-residue peptide as chain B (residues 1–14, free charged termini); no waters or ligands. Peptide residue 9 is a non-canonical amino acid, N6-acryloyl-L-lysine, named KAQ in the PDB. Its acrylamide has already reacted with Cys145 of the protein (thia-Michael addition): the side chain continues from NZ (with HZ) as C1(=O1)–C2–C3, and C3 is bonded to the SG of Cys145. I want ff19SB for everything, including KAQ, and OPC water. Please write the parametrization workflow for KAQ (charges and any missing parameters) and the tleap input that builds the solvated, neutralized system with the covalent bond, and save them as files.
