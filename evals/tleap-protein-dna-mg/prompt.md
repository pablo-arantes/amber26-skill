---
tags: [amber-md]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

I need a tleap script for a protein–DNA complex. complex.pdb has one protein chain, a 20-bp B-DNA duplex, and two crystallographic Mg2+ ions (residue name MG). Use ff19SB, the current recommended DNA force field, and OPC water in a truncated octahedron with a 12 Å buffer; neutralize with Na+ and add 150 mM NaCl. Which Mg2+ parameters should I load for OPC, and is there anything extra I need to do for them before running pmemd?
