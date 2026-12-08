---
type: llm
focus: trace
weight: 1
---

The tleap input sources leaprc.protein.ff19SB, loads KAQ's library or prep and frcmod files before loadPdb, sources leaprc.water.opc after the protein force field, runs check, solvates with OPCBOX, neutralizes with ions, and writes the topology with saveAmberParm.
