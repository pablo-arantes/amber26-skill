Short version: don't queue this one yet. Four settings will either stop pmemd at startup or give you a trajectory you can't use, and the output settings would slow the GPU down and write terabytes of data. A corrected file is further down (also saved as `prod.in`).

## Must fix

**1. `dt=0.004` without hydrogen mass repartitioning.** With normal hydrogen masses and SHAKE on bonds to hydrogen (`ntc=2`), 2 fs is the limit. SHAKE leaves the angle bends and torsions that involve hydrogen unconstrained, and they're too fast for a 4 fs step. Expect anything from heating and energy drift to SHAKE failures or a crash. Use `dt=0.002`, or repartition the topology (see "If you'd rather keep 4 fs" below).

**2. `ntt=3` with `gamma_ln=0.0` means no thermostat.** `gamma_ln` is the Langevin collision frequency. At zero there's no friction and no random force, so nothing holds the temperature at 300 K and you're effectively running NPH. Zero is also the default, so it always has to be set explicitly. Use `gamma_ln=1.0` (1–2 ps⁻¹ is the usual range).

**3. `irest=1` and `ntx=1` contradict each other.** `irest=1` means "continue from the previous run's velocities", but `ntx=1` means "read coordinates only". The manual requires `ntx` ≥ 4 when `irest=1`, so use `ntx=5`. Make sure `-c` points at the restart file from your last NPT equilibration step, since that file holds the coordinates, velocities and box.

**4. The quotes around `restraintmask` are curly.** In what you pasted, the mask is wrapped in typographic quotes (`’...’`), not ASCII apostrophes (`'`). If the real file has them too, the Fortran namelist read will either fail or produce a mangled mask. These quotes usually come in when the text passes through Word, email or a chat app. To check the actual file (no output means it's plain ASCII):

```
grep -nP '[^\x00-\x7F]' prod.in
```

## Should fix

**5. Cα restraints in production.** `ntr=1` with 0.5 kcal/mol/Å² on every Cα of residues 1–250 keeps each Cα within roughly 1–1.5 Å (RMS) of the reference structure. That suppresses loop, domain and other large-scale motions for the whole run. It looks like a leftover from equilibration, so I've removed it from the corrected file. If you do want it (for example, to hold a model's fold), keep the line with straight quotes (`restraintmask=':1-250@CA'`). Also add `-ref <reference.rst7>` to the pmemd.cuda command, because otherwise pmemd has no reference coordinates. Then check that mdout reports the mask matching 250 atoms.

**6. Output every 50 steps.** `ntwx=50` over this run is 5 million frames. NetCDF stores 12 bytes per atom per frame, so a 50,000-atom box would produce about 3 TB of trajectory, and `ntpr=50` adds several GB of mdout. Frequent output also slows pmemd.cuda: every print step needs a full energy evaluation, and every write step needs a GPU-to-host copy plus disk I/O.

Setting `ntpr=5000, ntwx=5000` (one frame every 10 ps at 2 fs) gives 100,000 frames per µs, about 60 GB at 50k atoms. If disk is tight, you can:
- write every 25,000–50,000 steps instead, or
- set `ntwprt` to the last protein atom so only the solute is saved (you'd then analyze with a solvent-stripped topology).

**7. Run length depends on dt.** 250,000,000 × 4 fs = 1 µs, but at 2 fs the same `nstlim` gives only 500 ns. The corrected file uses `nstlim=500000000` to keep 1 µs.

At 2 fs that's probably a day or more on one GPU, so check it against your queue's wall-time limit. A short test run (e.g. `nstlim=50000`) shows the real ns/day in `mdinfo`. If 1 µs won't fit in one job, run chained segments of `nstlim=50000000` (100 ns each), each starting from the previous segment's restart.

**8. `vlimit=20.0` is already the default.** The line changes nothing. Velocity capping also doesn't fix instability: if it ever kicks in during production, something upstream is wrong (here, the 4 fs step). I deleted it.

## Already fine

- `ntc=2, ntf=2` and `cut=9.0`.
- NPT with the Monte Carlo barostat (`ntb=2, ntp=1, barostat=2, pres0=1.0`).
- `ig=-1`. It gives a fresh random seed on every restart, which avoids Langevin synchronization artifacts.
- `ioutfm=1` and `ntwr=100000`.
- `iwrap=1`. Just run `autoimage` in cpptraj before analysis.

## Corrected input (`prod.in`)

```
Production run: NPT, 300 K, 2 fs, standard hydrogen masses
&cntrl
 imin=0, irest=1, ntx=5,
 nstlim=500000000, dt=0.002,
 ntc=2, ntf=2, cut=9.0,
 ntb=2, ntp=1, barostat=2, pres0=1.0,
 ntt=3, gamma_ln=1.0, temp0=300.0, ig=-1,
 ntpr=5000, ntwx=5000, ntwr=100000,
 ioutfm=1, iwrap=1,
/
```

```
pmemd.cuda -O -i prod.in -p system.prmtop -c equil_final.rst7 \
    -o prod.out -r prod.rst7 -x prod.nc -inf prod.mdinfo
```

(Substitute your own file names.)

**If you'd rather keep 4 fs:**
1. Repartition the hydrogen masses in ParmEd: run `HMassRepartition`, then `outparm system.hmr.prmtop`.
2. Use that topology with `dt=0.004, nstlim=250000000`, and set `ntpr=2500, ntwx=2500` to keep 10 ps per frame.
3. Ideally, re-run at least the final equilibration stage with the new topology before production.

## Implicit-solvent test with `igb=5`

- **cut:** no cutoff. GB is non-periodic, so use `cut=999.0` with `ntb=0`. pmemd.cuda only supports GB with a cutoff at least as large as the system anyway. Leave `rgbmax` at its default.
- **PBRadii:** `mbondi2`. igb=5 (OBC II) was parameterized with that radius set, and so was igb=2. For comparison, igb=1 uses mbondi and igb=8 uses mbondi3.

Build a separate dry, non-periodic topology for this, with matching dry coordinates:
- no water and no box;
- normally no counterions either (use `saltcon` instead).

To set the radii, run `set default PBRadii mbondi2` in tleap before `saveAmberParm`. If you already have a dry topology, ParmEd's `changeRadii mbondi2` does the same. Either way, confirm that the `%FLAG RADIUS_SET` entry in the prmtop says mbondi2.

Here's a minimal test input (10 ns; run it after a short minimization):

```
GB test: OBC II (igb=5), 300 K, 2 fs
&cntrl
 imin=0, irest=0, ntx=1,
 nstlim=5000000, dt=0.002,
 ntc=2, ntf=2,
 ntb=0, igb=5, cut=999.0, saltcon=0.15,
 ntt=3, gamma_ln=1.0, temp0=300.0, tempi=300.0, ig=-1,
 ntpr=5000, ntwx=5000, ntwr=50000,
 ioutfm=1,
/
```

One aside: if you're using ff14SB, `igb=8` with mbondi3 (and ff14SBonlysc) is the better-validated GB combination for proteins. If you stay with igb=5, use mbondi2.
