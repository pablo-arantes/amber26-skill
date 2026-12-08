# Dual-boost GaMD with pmemd.cuda (HMR, 4 fs, 300 K) in one run

The whole protocol is one pmemd.cuda job of 140,000,000 steps × 4 fs = 560 ns:

| Stage | Steps | Time | What pmemd does |
|---|---|---|---|
| cMD, preparation | 0 – 0.5 M | 0 – 2 ns | Ordinary MD with no statistics collected (`ntcmdprep`) |
| cMD, statistics | 0.5 M – 2.5 M | 2 – 10 ns | Ordinary MD. Collects Vmax, Vmin, Vavg and σV for the total and dihedral energy (`ntcmd`) |
| GaMD equilibration, preparation | 2.5 M – 3.0 M | 10 – 12 ns | Boost on, using E and k0 from the cMD statistics, with no updates (`ntebprep`) |
| GaMD equilibration | 3.0 M – 15.0 M | 12 – 60 ns | Boost on. The statistics, E and k0 keep updating (`nteb`). Writes `gamd-restart.dat` at the end |
| Production | 15.0 M – 140.0 M | 60 – 560 ns | Boost parameters fixed: **500 ns** |

GaMD stage lengths are given in steps, and pmemd's defaults assume a 2 fs step. So every stage length here is set explicitly for 4 fs, where 1 ns = 250,000 steps.

## 1. Input file: `gamd_1.mdin`

```
Dual-boost GaMD, HMR 4 fs, NVT 300 K: 10 ns cMD + 50 ns GaMD equilibration + 500 ns production
 &cntrl
  imin = 0, irest = 1, ntx = 5,
  nstlim = 140000000, dt = 0.004,
  ntc = 2, ntf = 2,
  ntb = 1, cut = 9.0, iwrap = 1,
  ntt = 3, temp0 = 300.0, gamma_ln = 1.0, ig = -1,
  ntpr = 2500, ntwx = 2500, ntwr = 250000,
  ntxo = 2, ioutfm = 1,
  igamd = 3, irest_gamd = 0,
  iEP = 1, iED = 1,
  sigma0P = 6.0, sigma0D = 6.0,
  ntcmdprep = 500000, ntcmd = 2500000,
  ntebprep = 500000, nteb = 12500000,
  ntave = 500000,
 /
```

Why these settings:

- **Time step.** `dt = 0.004` with `ntc = 2, ntf = 2` (SHAKE on bonds to hydrogen). 4 fs is safe because the topology has repartitioned hydrogen masses. pmemd keeps the OPC waters rigid on its own (SETTLE). Use `complex_solv.hmr.parm7` for every segment, including restarts.
- **Start.** `irest = 1, ntx = 5` continues from `equil.rst7` with its velocities and box.
- **Ensemble.** NVT (`ntb = 1`). Your NPT run already set the density, and constant volume is the usual GaMD setup. It also keeps box-volume fluctuations out of the potential-energy statistics that the boost is built from.
- **Thermostat.** Langevin at 300 K with `gamma_ln = 1`. `ig = -1` gives every run a new random seed, which matters after restarts.
- **Cutoff.** `cut = 9.0` Å. If you equilibrated with a different cutoff, use that one instead.
- **Dual boost.** `igamd = 3` boosts the total potential and adds an extra boost on the dihedral energy.
  - `iEP = iED = 1` puts both threshold energies at the lower bound, E = Vmax. This is the default and the conservative choice.
  - `sigma0P = sigma0D = 6.0` kcal/mol (about 10 k_BT at 300 K) caps the standard deviation of each boost. That keeps the cumulant reweighting accurate.
- **Stage lengths and `ntave`.** 10 ns of cMD and 50 ns of GaMD equilibration are typical for a solvated protein of this size. The manual recommends `ntave` of about 4 × the number of atoms (about 368,000 here) and requires `ntcmd` and `nteb` to be multiples of `ntave`. 500,000 steps (2 ns) meets that, and every stage boundary falls exactly on a multiple of it.
- **Output.**
  - `ntwx = 2500` saves a frame every 10 ps: 6,000 frames before production and 50,000 during it.
  - `gamd.log` is written at the same interval, so every frame has its boost energy.
  - `ntwr = 250000` writes a restart every 1 ns, so a crash costs at most 1 ns. The end of equilibration (step 15,000,000) is itself a restart point.
  - `ntpr = 2500` costs almost nothing extra, because GaMD computes the energy every step anyway.
- **Disk.** At 92k atoms each frame is about 1.1 MB, so the whole run needs roughly 62 GB. If you don't need the water, add `ntwprt = <number of the last protein/ligand atom>`. That makes the trajectory about 10–20× smaller and doesn't affect `gamd.log`.

## 2. Run command

pmemd writes `gamd.log` and `gamd-restart.dat` into the working directory under those names, so give the run its own directory:

```bash
mkdir -p gamd && cd gamd
cp ../complex_solv.hmr.parm7 ../equil.rst7 ../gamd_1.mdin .   # or use full paths
export CUDA_VISIBLE_DEVICES=0                                  # pick the GPU
pmemd.cuda -O -i gamd_1.mdin -p complex_solv.hmr.parm7 -c equil.rst7 \
           -o gamd_1.out -r gamd_1.rst7 -x gamd_1.nc -inf gamd_1.mdinfo
```

The run writes these files:

- `gamd_1.out`, `gamd_1.nc` and `gamd_1.rst7`. The restart is NetCDF and is rewritten every 1 ns.
- `gamd.log`, with one row per frame. Column 2 is the step, column 7 is the total-potential boost and column 8 is the dihedral boost, all in kcal/mol.
- `gamd-restart.dat`, which appears at step 15,000,000 (about 60 ns in). **Copy it somewhere safe.** It holds the equilibrated boost statistics, and you can't restart production without it.

Check once production is under way:

- The GaMD parameter updates printed in `gamd_1.out` (k0P, k0D, thresholds) should have levelled off by the end of equilibration.
- Each boost part should have a standard deviation of about 6 kcal/mol or less, and the total boost should look roughly Gaussian:

```bash
awk '!/^#/ && $2 > 15000000 {n++; p+=$7; pp+=$7*$7; d+=$8; dd+=$8*$8; t=$7+$8; s+=t; ss+=t*t}
     END {printf "%d production frames\n", n
          printf "potential boost %6.2f +- %5.2f\n", p/n, sqrt(pp/n-(p/n)^2)
          printf "dihedral boost  %6.2f +- %5.2f\n", d/n, sqrt(dd/n-(d/n)^2)
          printf "total boost     %6.2f +- %5.2f kcal/mol\n", s/n, sqrt(ss/n-(s/n)^2)}' gamd.log
```

For reweighting (for example with PyReweighting), use only production: frames 6001 onward and the `gamd.log` rows with step > 15,000,000. Because `iwrap = 1`, run cpptraj `autoimage` before any structural analysis.

## 3. Restarting production if the job gets killed

During production the boost parameters are fixed, so restarting needs two things:

- Continue the MD from the last restart file (`irest = 1, ntx = 5`).
- Set `irest_gamd = 1`. pmemd then skips the cMD and equilibration stages (it sets `ntcmd = nteb = 0`) and rebuilds E and k0 from the statistics in `./gamd-restart.dat`.

Keep `igamd`, `iEP`, `iED`, `sigma0P` and `sigma0D` exactly as in the first run, or you will get a different boost. Keep `dt`, `temp0`, `cut` and the topology the same as well.

**If the job died before step 15,000,000** (so there is no `gamd-restart.dat` yet), it never reached production. Just rerun section 2 from `equil.rst7`.

Restart template, `gamd_restart.mdin`. It matches `gamd_1.mdin` except that `irest_gamd = 1` and the stage keywords are removed. The procedure below fills in `NSTEPS_LEFT`; if it's still there, pmemd stops with a namelist error.

```
Dual-boost GaMD production restart: boost parameters read from gamd-restart.dat
 &cntrl
  imin = 0, irest = 1, ntx = 5,
  nstlim = NSTEPS_LEFT, dt = 0.004,
  ntc = 2, ntf = 2,
  ntb = 1, cut = 9.0, iwrap = 1,
  ntt = 3, temp0 = 300.0, gamma_ln = 1.0, ig = -1,
  ntpr = 2500, ntwx = 2500, ntwr = 250000,
  ntxo = 2, ioutfm = 1,
  igamd = 3, irest_gamd = 1,
  iEP = 1, iED = 1,
  sigma0P = 6.0, sigma0D = 6.0,
 /
```

Run these commands in the `gamd` directory:

```bash
ls -l gamd-restart.dat                     # must exist (see above)
cp gamd-restart.dat gamd-restart.dat.bak
mv gamd.log gamd_1.log                     # the restart writes a new ./gamd.log; keep segment 1's

# Step reached by the last restart file = (its time - start time of gamd_1) / dt
t0=$(awk -F= '/begin time read from input coords/ {print $2+0; exit}' gamd_1.out)
tr=$(ncdump -v time gamd_1.rst7 | awk '$1=="time" && $2=="=" {print $3}')
#   no ncdump?  tr=$(python -c "import parmed; print(parmed.amber.Rst7.open('gamd_1.rst7').time)")
nstep_done=$(awk -v a="$t0" -v b="$tr" 'BEGIN {printf "%d", (b - a)/0.004 + 0.5}')
nstep_left=$((140000000 - nstep_done))
echo "restart file at step $nstep_done (a multiple of 250000); $nstep_left steps ($((nstep_left / 250000)) ns) to go"

sed "s/NSTEPS_LEFT/$nstep_left/" gamd_restart.mdin > gamd_2.mdin
pmemd.cuda -O -i gamd_2.mdin -p complex_solv.hmr.parm7 -c gamd_1.rst7 \
           -o gamd_2.out -r gamd_2.rst7 -x gamd_2.nc -inf gamd_2.mdinfo
mv gamd.log gamd_2.log                     # after it has finished
```

- `-c` and `-r` must name different files, so the new run never overwrites the restart it is reading.
- To confirm the boost was picked up, look at the first rows of the new `gamd.log`: columns 7 and 8 should already be nonzero. If they are zero, pmemd went back into a cMD stage.
- If the job is killed again, repeat with `gamd_3.*`, starting from `gamd_2.rst7`. Always take `t0` from `gamd_1.out`. The time carries over through restarts, so `nstep_done` counts from the very beginning.
- If you resume on another machine, copy `gamd-restart.dat` there too.

**Remove the overlap before analysis.** `gamd_1` ran for up to 1 ns after its last restart write, and `gamd_2` repeats that stretch. Keep `gamd_1` only up to the restart step, so that frames and boost rows still pair up one to one:

```bash
last=$((nstep_done / 2500))                # last gamd_1 frame covered by the restart file
cpptraj -p complex_solv.hmr.parm7 <<EOF
trajin gamd_1.nc 6001 $last
trajin gamd_2.nc
trajout gamd_prod.nc
run
EOF
awk -v n="$nstep_done" '!/^#/ && $2 > 15000000 && $2 <= n' gamd_1.log >  gamd_prod.log
awk '!/^#/' gamd_2.log >> gamd_prod.log
```

Frame 6001 is the first production frame (step 15,002,500). The line count of `gamd_prod.log` must equal the frame count of `gamd_prod.nc`; check it with `cpptraj -p complex_solv.hmr.parm7 -y gamd_prod.nc -tl`. If the killed job's last few frames or log rows never reached the disk, cut both files at the last step they both contain. A small gap doesn't harm reweighting, because every frame still carries its own boost.

## Options

- **Wall-time limits.** You can use the same restart scheme to run production in planned pieces. Set `nstlim = 40000000` in `gamd_1.mdin` (60 ns of setup + 100 ns of production), then use the restart template with `nstlim = 25000000` (100 ns) for each later job.
- **Stronger acceleration.** `iEP = 2` and/or `iED = 2` moves the threshold to the upper bound. Check the boost distribution again if you do this.
- **Amber 18 or older.** Use the single flag `iE = 1` instead of `iEP`/`iED`; the separate flags arrived in Amber 20.
- **NPT.** `ntb = 2, ntp = 1, barostat = 2, pres0 = 1.0` also runs, but NVT is the standard choice for GaMD.
