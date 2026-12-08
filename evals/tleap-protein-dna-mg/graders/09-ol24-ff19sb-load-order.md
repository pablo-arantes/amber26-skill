---
type: llm
focus: trace
weight: 1
---

The script sources leaprc.DNA.OL24 before leaprc.protein.ff19SB (in AmberTools 26, leaprc.DNA.OL24 sources the ff14SB combined leaprc, which would replace the ff19SB residue templates) and loads ff-nucleic-OL24.frcmod again after leaprc.protein.ff19SB, so the DNA keeps the OL24 chi torsions.
