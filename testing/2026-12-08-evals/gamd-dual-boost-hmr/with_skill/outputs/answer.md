# Dual-boost GaMD, 4 fs HMR, 300 K, pmemd.cuda

There are two input files:

- `gamd_dual.in` runs everything in one pmemd.cuda job: conventional MD (cMD), then GaMD equilibration, then 500 ns of production.
- `gamd_prod_restart.in` picks production back up with `irest_gamd=1` if the job is killed.

I checked both with the amber-md input checker for pmemd.cuda: **0 errors, 0 warnings**. The one note is that `dt=0.004` needs HMR masses, which it can't check without your parm7 (see "Check with your files" below). Citations are to the Amber26 Reference Manual (section, PDF page). `[choice]` marks a value I picked for your system rather than a manual default.

## gamd_dual.in

```
GaMD dual boost (igamd=3), 4 fs HMR, NVT 300 K: cMD 12 ns + GaMD equilibration 48 ns + production 500 ns
 &cntrl
  imin=0, irest=1, ntx=5,                    ! continue from equil.rst7: coordinates, velocities, box (§23.6.2 p.434)
  nstlim=140000000, dt=0.004,                ! ntcmd + nteb + 125,000,000 (500 ns); 4 fs needs SHAKE + HMR (§26.3.7 p.530, §23.6.6 p.437)
  ntc=2, ntf=2, tol=0.000001,                ! SHAKE on bonds to H (§23.6.9 p.442, §23.7.1 p.458); tol as in the GaMD sample (§26.3.8 p.532)
  ntb=1, cut=8.0, iwrap=1,                   ! [choice] NVT at the NPT-equilibrated volume, as in the GaMD sample (§26.3.8 p.532); PME cut (§23.7.1 p.459)
  ntt=3, gamma_ln=2.0, temp0=300.0, ig=-1,   ! Langevin 300 K; gamma_ln must be set, its default 0 equals ntt=0 (§23.6.7 p.438-440)
  ntpr=5000, ntwx=2500, ntwr=500000,         ! [choice] energies 20 ps, frames + gamd.log 10 ps, restart every 2 ns (§23.6.3 p.434-435, §24.6.6 p.509)
  ntxo=2, ioutfm=1,                          ! NetCDF restart and trajectory (the defaults; §23.6.3 p.434-435)
  igamd=3, iE=1, irest_gamd=0,               ! dual boost (dihedral + total potential), E = Vmax, new GaMD run (§26.3.6 p.527-529)
  ntave=375000,                              ! [choice] about 4 x the atom count (4 x 92,000 = 368,000) (§26.3.6 p.529)
  ntcmdprep=750000, ntcmd=3000000,           ! cMD: 3 ns prep, 12 ns in all; multiples of ntave (§26.3.6 p.528-529)
  ntebprep=750000, nteb=12000000,            ! GaMD equilibration: 3 ns prep, 48 ns in all; multiples of ntave (§26.3.6 p.529)
  sigma0P=6.0, sigma0D=6.0,                  ! upper limits of the boost std. dev., kcal/mol (defaults; §26.3.6 p.529)
 /
```

How the 140,000,000 steps (560 ns at 4 fs) are split (§26.3.6 p.528-529; algorithm in §26.3.7 p.530):

| Stage | Steps | Time | What happens |
|---|---|---|---|
| cMD prep | 1 – 750,000 | 3 ns | no boost, no statistics |
| cMD statistics | 750,001 – 3,000,000 | 9 ns | Vmax, Vmin, Vavg, σV collected |
| GaMD equilibration prep | 3,000,001 – 3,750,000 | 3 ns | boost on, statistics not updated |
| GaMD equilibration | 3,750,001 – 15,000,000 | 45 ns | statistics, E and k0 updated; `gamd-restart.dat` written at the end |
| Production | 15,000,001 – 140,000,000 | 500 ns | fixed boost |

## Run command

```
export CUDA_VISIBLE_DEVICES=0
pmemd.cuda -O -i gamd_dual.in -o gamd.out -p complex_solv.hmr.parm7 -c equil.rst7 \
           -r gamd.rst7 -x gamd.nc -inf gamd.mdinfo -gamd gamd.log
```

- The run line follows §24.6.5 p.509 and §23.2 p.429.
- `CUDA_VISIBLE_DEVICES` picks the GPU (§24.6.5 p.509).
- `-gamd` names the GaMD log that reweighting needs (§26.3.6 p.527).
- Run each GaMD job in its own directory. The manual gives no way to rename `gamd-restart.dat`, so two GaMD jobs sharing a directory would overwrite each other's file.

**Check with your files.** Run this before starting. It checks that the hydrogens really carry HMR masses, compares ntave with your exact atom count, and checks the GPU rule that the box must be at least 3 x cut in every direction (§24.6 p.505):

```
python3 amber-md/scripts/check_input.py --engine pmemd.cuda \
        --prmtop complex_solv.hmr.parm7 --inpcrd equil.rst7 gamd_dual.in
```

## Choices you may want to change

- **NVT (`ntb=1`).** The run keeps the volume from equil.rst7, as the manual's GaMD sample does (§26.3.8 p.532). The GaMD section doesn't discuss running under a barostat. If you want NPT anyway, use `ntb=2, ntp=1, barostat=2`; Monte Carlo is the barostat the GPU notes prefer (§24.6.6 p.510).
- **Stage lengths.** The manual's defaults for the four stage lengths (200,000 / 1,000,000 / 200,000 / 1,000,000) are given for a **2 fs** time step (§26.3.6 p.528-529). They also aren't multiples of an ntave near 4 x 92,000, and the manual requires that.
  - So I set the stages by time: 12 ns of cMD and 48 ns of GaMD equilibration.
  - The manual says nteb may need to be longer than the default so that the statistics and E/k0 level off before production (§26.3.6 p.529).
  - A split of roughly 10 ns cMD and 50 ns equilibration before production is common GaMD practice, not a manual rule.
  - If you shorten or lengthen a stage, keep it a multiple of ntave and change nstlim to match.
- **`ntave=375000`.** This is about 4.08 x 92,000. Set it from the exact atom count in your parm7 and keep ntcmdprep, ntcmd, ntebprep and nteb multiples of it (§26.3.6 p.529).
  - The GPU tip to avoid ntave ≠ 0 (§24.6.6 p.510) is about the running-average printout. GaMD needs ntave, so ignore that tip here.
- **`iE=1`, `sigma0P=sigma0D=6.0`.** These are the manual's defaults and the values in its sample. `iE=2` raises the threshold E to the upper bound, giving a stronger boost (§26.3.6 p.528).
- **`gamma_ln=2.0`.** The manual's GaMD sample leaves gamma_ln out. With ntt=3 that means the default 0, which is the same as no thermostat (§23.6.7 p.438). The manual suggests about 2-5 ps⁻¹ (p.440).
- **`cut=8.0`.** This is the value in the GaMD sample, and the manual calls 8.0 "usually a good value" for PME (§23.7.1 p.459). OPC's published properties were computed with an 8 Å cutoff (§3.7.1 p.57). If you equilibrated with a different cutoff, you may prefer to keep that one.
- **Output size.**
  - With `ntwx=2500` you get a frame and a gamd.log line every 10 ps: 56,000 frames in all, 50,000 of them in production (gamd.log is written every ntwx steps, §26.3.6 p.527).
  - Full-system NetCDF frames are about 1.1 MB each, so roughly 62 GB in total.
  - To make this smaller: if protein and ligand come first in the topology, set `ntwprt` to the ligand's last atom number, so only atoms 1 to ntwprt are written (§23.6.3 p.436).
  - To get more frames for reweighting, lower ntwx to 1000. Don't go below 100 on GPUs (§24.6.6 p.509).
- **Restart writes.** A restart file is written every 2 ns (`ntwr=500000`). The GPU notes want ntwr above 100,000 (§24.6.6 p.509), and a crash then costs you at most 2 ns.
- **HMR with OPC.** HMassRepartition leaves water alone by default because water is constrained with SETTLE (§15.2.2.25 p.311), which is right for OPC. The special HMR step in §3.7.1.1 p.58 is only for OPC3-pol.

**Analysis.** Use production only: frames 6,001-56,000 of gamd.nc and the matching gamd.log lines. Before step 15,000,000 there is either no boost or a boost that is still being adjusted (§26.3.7 p.530). Restricting reweighting to production frames is standard GaMD practice.

## Restarting production if the job is killed

`irest_gamd=1` reads `gamd-restart.dat` (Vmax, Vmin, Vavg, σV) and sets ntcmd = nteb = 0, so the restarted job runs production only (§26.3.6 p.529). That file is written at the end of GaMD equilibration (§26.3.6 p.529). The §26.3.7 pseudocode, which spells the name `gamd_restart.dat`, also writes it once after cMD (p.530).

1. **Check whether production had started.** Production begins after step 15,000,000 (60 ns into the job).
   - If the job died before that, `gamd-restart.dat` is missing or holds only cMD statistics. Rerun `gamd_dual.in` from equil.rst7.
   - Once the job is past 60 ns, copy the file somewhere safe (`cp gamd-restart.dat gamd-restart.dat.bak`). A new `irest_gamd=0` run in that directory would overwrite it.
2. **Count the steps done.** With irest=1, the simulation time carries over from the input coordinates (§23.6.6 p.437). So

   `n_done = (t_rst − t_equil) / 0.004`

   - `t_rst` is the time (ps) stored in the last `gamd.rst7`, and `t_equil` is the time stored in `equil.rst7`.
   - For NetCDF restarts, `ncdump -v time gamd.rst7` prints it. In an ASCII restart it is on line 2. Neither method is in the Amber manual.
   - Restarts are written only every 500,000 steps, so round n_done to the nearest multiple of 500,000.
   - Don't read the step count from the killed job's mdout or mdinfo. By default pmemd only reopens mdout every 300 s and mdinfo every 60 s (§24.3 p.502), so they can lag behind the last restart write.
3. **Set `nstlim`** in `gamd_prod_restart.in` to `140,000,000 − n_done`.
   - Example: t_rst − t_equil = 300,000 ps gives n_done = 75,000,000, so nstlim = 65,000,000. That is 240 ns of production done and 260 ns to go; 65,000,000 is the value in the file.
   - Leave everything else as it is. In particular, keep igamd, iE, sigma0P and sigma0D identical so the boost is unchanged.
4. **Run it in the same directory** as `gamd-restart.dat`, with new output names so nothing from the first job is overwritten:

   ```
   pmemd.cuda -O -i gamd_prod_restart.in -o gamd_r1.out -p complex_solv.hmr.parm7 -c gamd.rst7 \
              -r gamd_r1.rst7 -x gamd_r1.nc -inf gamd_r1.mdinfo -gamd gamd_r1.log
   ```

   - The first TIME(PS) printed in gamd_r1.out should be t_rst + 20 ps.
   - `ig=-1` gives the restart a new random seed, which the manual asks for with ntt=3 (§23.6.7 p.438-439).
   - If the job dies again, use the same formula with the newest restart file (time still counts from t_equil), `-c gamd_r1.rst7` and `_r2` output names.
5. **Join the pieces.** The killed job wrote frames after its last restart point. That stretch gets simulated again, so drop it:
   - Keep gamd.nc frames 6,001 to n_done/2,500, then all of gamd_r1.nc. In cpptraj: `trajin gamd.nc 6001 <n_done/2500>` then `trajin gamd_r1.nc` (§38.11.4 p.795).
   - Keep the gamd.log lines for the same steps, then all of gamd_r1.log.

`gamd_prod_restart.in` (only `nstlim` and `irest_gamd` differ from the first input):

```
GaMD dual boost production restart (igamd=3, irest_gamd=1): reads gamd-restart.dat, runs production only
 &cntrl
  imin=0, irest=1, ntx=5,                    ! continue from the last restart file of the killed run (§23.6.2 p.434)
  nstlim=65000000, dt=0.004,                 ! [set] 140,000,000 - steps already done (answer.md); 65,000,000 = example, last restart 300 ns in
  ntc=2, ntf=2, tol=0.000001,                ! unchanged
  ntb=1, cut=8.0, iwrap=1,                   ! unchanged
  ntt=3, gamma_ln=2.0, temp0=300.0, ig=-1,   ! ig=-1 gives the restart a new random seed, as ntt=3 needs (§23.6.7 p.438-439)
  ntpr=5000, ntwx=2500, ntwr=500000,         ! unchanged
  ntxo=2, ioutfm=1,                          ! unchanged
  igamd=3, iE=1, irest_gamd=1,               ! restart: reads gamd-restart.dat and sets ntcmd = nteb = 0 (§26.3.6 p.529)
  ntave=375000,                              ! unchanged
  ntcmdprep=750000, ntcmd=3000000,           ! unchanged; ntcmd and nteb are set to 0 by irest_gamd=1
  ntebprep=750000, nteb=12000000,            ! unchanged
  sigma0P=6.0, sigma0D=6.0,                  ! keep igamd, iE, sigma0P, sigma0D as in the first run, so the boost is the same
 /
```

You can use the same `irest_gamd=1` input to split production into shorter jobs on purpose, for example if your queue has a walltime limit.
