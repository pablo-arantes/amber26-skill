---
tags: [amber-md]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Can you check my production input before I queue it on the GPU nodes? It's for pmemd.cuda with a regular topology (no hydrogen mass repartitioning).

```
Production run
&cntrl
 imin=0, irest=1, ntx=1,
 nstlim=250000000, dt=0.004,
 ntc=2, ntf=2, cut=9.0,
 ntb=2, ntp=1, barostat=2, pres0=1.0,
 ntt=3, gamma_ln=0.0, temp0=300.0, ig=-1,
 ntr=1, restraint_wt=0.5, restraintmask=’:1-250@CA’,
 ntpr=50, ntwx=50, ntwr=100000,
 vlimit=20.0,
 ioutfm=1, iwrap=1,
/
```

Also, for a quick implicit-solvent test of the same protein with igb=5, what cut should I use and which PBRadii should the topology have?
