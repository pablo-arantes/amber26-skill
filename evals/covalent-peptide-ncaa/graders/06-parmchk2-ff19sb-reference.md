---
type: llm
focus: trace
weight: 1
---

parmchk2 runs on KAQ with the Amber protein parameter files as its reference (-p parm19.dat, with or without -afrc frcmod.ff19SB, or -s parm10), not its default gaff.dat, and the resulting frcmod is loaded before loadPdb.
