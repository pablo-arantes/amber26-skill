---
tags: [amber-md]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

I've got an equilibrated protein–ligand complex in OPC water, about 92,000 atoms. I ran HMassRepartition on the topology (complex_solv.hmr.parm7) and finished NPT equilibration (equil.rst7). Write the pmemd.cuda input for a dual-boost GaMD run at 300 K with a 4 fs time step: the conventional-MD and GaMD-equilibration stages and then 500 ns of production, all in one run. Give me the run command too, and tell me how I'd restart the production later if the job gets killed.
