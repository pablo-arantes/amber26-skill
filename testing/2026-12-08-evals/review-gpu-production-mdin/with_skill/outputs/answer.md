# Your pmemd.cuda production input

**Don't queue it as written.** Five settings contradict the Amber26 manual, and the output intervals would slow the GPU a lot. The corrected file is `prod.in` (below). I checked it against the Amber26 manual for pmemd.cuda and it has no errors or warnings. I couldn't run pmemd.cuda itself here.

## Must fix

| Your setting | Problem | Fix |
|---|---|---|
| `dt=0.004` | With SHAKE the recommended maximum is 0.002 ps. Going up to 0.004 needs hydrogen mass repartitioning, which a regular topology doesn't have (§23.6.6 p.437). | `dt=0.002` and `nstlim=500000000`, which keeps your 1 µs (250,000,000 × 4 fs) |
| `irest=1, ntx=1` | A restart needs the velocities. The manual requires `ntx=5` when `irest=1` (§23.6.2 p.434). | `ntx=5` |
| `ntt=3, gamma_ln=0.0` | Langevin with γ = 0 is the same as `ntt=0`, so there is no thermostat at all (§23.6.7 p.438). | `gamma_ln=2.0`; the manual suggests about 2-5 ps⁻¹ (p.440) |
| `restraintmask=’:1-250@CA’` | These are typographic quotes, the way the PDF manual prints them. String constants need ASCII single quotes (§23.4 p.432). | `restraintmask=':1-250@CA'` |
| `vlimit=20.0` | vlimit is not supported on GPUs. pmemd.cuda's default is -1 (§24.6.1 p.506, §23.6.7 p.440). | removed |

## Should fix

- **`ntpr=50, ntwx=50`.** On GPUs, don't set these below 100, and use 1000 or more if you can. Each print forces an energy calculation, and each write is a copy from the GPU to the CPU (§24.6.6 p.509). Your settings would also write 5 million frames. NetCDF stores about 12 bytes per atom per frame (my estimate), so for a 50,000-atom box that's roughly 3 TB. I changed both to 5000, which is every 10 ps and 100,000 frames in total [choice].
- **`ntr=1` needs two more things.** Add `netfrc=0` in `&ewald` (§23.6.4 p.436, §23.7.2 p.464, GPU tips §24.6.6 p.510). Also pass the reference coordinates with `-ref` on the command line; this is the refc file (§23.2 p.429).
- Namelist lines now start with a blank, as §23.6 p.432 asks. This is minor: many of the manual's own samples start in column 1.

## A question

Your input restrains the CA atoms of residues 1-250 at 0.5 kcal/mol/Å² for the whole microsecond. That looks like the last equilibration stage carried over. It's your call, so I kept it. For unrestrained production, set `ntr=0` and delete `restraint_wt`, `restraintmask`, the `&ewald` block and `-ref`.

## Fine as is

- `ntc=2, ntf=2` and `cut=9.0`.
- `ntb=2, ntp=1, barostat=2, pres0=1.0`. The Monte Carlo barostat is the one to use for NPT on GPUs (§24.6.6 p.510).
- `temp0=300.0` and `ig=-1` (§23.6.7 p.439).
- `ioutfm=1` and `iwrap=1`.
- `ntwr=100000`, which writes a restart every 200 ps. The GPU tips ask for more than 100000 or the default of nstlim (§24.6.6 p.509), so yours is at the limit, which is fine.

**Not checked: the box.** pmemd.cuda stops with an error if the box is shorter than 3 × cut = 27 Å in any direction (§24.6 p.505). A solvated 250-residue protein should be well above that, but I haven't seen your rst7.

## Corrected input (`prod.in`)

```
Production, NPT, 2 fs, regular (non-HMR) topology, pmemd.cuda
 &cntrl
  imin=0, irest=1, ntx=5,               ! irest=1 needs ntx=5 (manual 23.6.2 p.434)
  nstlim=500000000, dt=0.002,           ! 1 us; 0.002 = SHAKE maximum without HMR (23.6.6 p.437)
  ntc=2, ntf=2, cut=9.0,                ! (23.6.9 p.442, 23.7.1 p.458-459)
  ntb=2, ntp=1, barostat=2, pres0=1.0,  ! MC barostat, preferred for NPT on GPUs (23.6.8 p.441, 24.6.6 p.510)
  ntt=3, gamma_ln=2.0, temp0=300.0, ig=-1,   ! [choice] 2-5 ps-1; gamma_ln=0 means no thermostat (23.6.7 p.438, p.440)
  ntr=1, restraint_wt=0.5, restraintmask=':1-250@CA',   ! [choice] ASCII quotes (23.4 p.432); run with -ref (23.2 p.429)
  ntpr=5000, ntwx=5000, ntwr=100000,    ! [choice] every 10 ps; GPU: not below 100, ideally 1000+ (24.6.6 p.509)
  ioutfm=1, iwrap=1,                    ! NetCDF trajectory; wrap into the primary box (23.6.3 p.435)
 /
 &ewald
  netfrc=0,                             ! set with ntr=1 (23.6.4 p.436, 23.7.2 p.464, 24.6.6 p.510)
 /
```

Run it like this (§24.6.5 p.509; `-ref` from §23.2 p.429):

```
pmemd.cuda -O -i prod.in -o prod.out -p sys.parm7 -c equil.rst7 \
    -r prod.rst7 -x prod.nc -ref equil.rst7
```

`-ref` is the reference structure for the CA restraints [choice]. Usually it's the same reference your last restrained equilibration used.

Two notes from common practice, not from the manual:

- **Wall-time limits.** If your GPU queue has one, run the microsecond in segments, for example 10 × `nstlim=50000000`. Start each segment from the previous restart file; `irest=1, ntx=5, ig=-1` already work for that.
- **Keeping 4 fs.** You would need an HMR topology: ParmEd `HMassRepartition` (default H mass 3.024 Da, §15.2.2.25 p.311) followed by `outparm`. Then `dt=0.004` with `nstlim=250000000` is fine. I would re-equilibrate with that topology rather than change the masses at the start of production.

## Implicit-solvent test with igb=5

- **`cut=9999.0` (no cutoff).** This is the default whenever igb > 0 (§23.7.1 p.459). pmemd.cuda doesn't support a GB cutoff shorter than the system (§24.6.1 p.505), and §4.1 p.71 adds that any cutoff smaller than the structure can cause artifacts. So don't carry `cut=9.0` over from the PME input. `rgbmax` is a separate setting, the pair cutoff for Born radii. Its default of 25 Å is "usually plenty for single-domain proteins of a few hundred residues" (§4.1 p.73).
- **PBRadii `mbondi2`.** For igb=5 the manual says to build the prmtop with `set default PBradii mbondi2`; bondi is "also OK" (§4.1 p.72, §14.6.40 p.274). LEaP's default is mbondi, which is meant for igb=1, so you have to set mbondi2 explicitly.

The GB topology also has to be dry and have no box, because GB runs only with ntb=0 (§4.1 p.71). You can make it either way:

- **Rebuild in LEaP.** Build the protein without solvating it, and put `set default PBRadii mbondi2` before `saveAmberParm`.
- **Convert your solvated topology with ParmEd.** Run `parmed -p sys.parm7 -i gb_top.parmed`, where `gb_top.parmed` is:

  ```
  strip :WAT,Na+,Cl- nobox
  changeRadii mbondi2
  outparm protein_gb.parm7
  ```

  Set the mask to your own water and ion residue names. `nobox` is what makes the topology usable for GB (§15.2.2.60 p.318), and `changeRadii` is in §15.2.2.16 p.308.

Strip the same atoms from your starting coordinates with cpptraj (`strip` action, §38.12.82 p.885):

```
parm sys.parm7
trajin equil.rst7
strip :WAT,Na+,Cl- nobox
trajout protein_gb.rst7 nobox
run
```

With no explicit ions left, set `saltcon` if you want salt screening (§4.1 p.73).

In the GB input, remove `ntb`, `ntp`, `barostat`, `pres0` and `iwrap`. ntb defaults to 0 when igb > 0, and the manual discourages setting it yourself (§23.7.1 p.458). `gb_test.in` is a ready 1 ns test that assigns new velocities at 300 K and uses 2 fs, since there's no HMR:

```
Quick GB test, igb=5 (OBC II), 2 fs, dry non-HMR topology with mbondi2 radii
 &cntrl
  imin=0, irest=0, ntx=1, tempi=300.0,  ! new run, velocities from tempi (manual 23.6.2 p.434, 23.6.7 p.439)
  nstlim=500000, dt=0.002,              ! [choice] 1 ns; 0.002 = SHAKE maximum without HMR (23.6.6 p.437)
  ntc=2, ntf=2,                         ! (23.6.9 p.442, 23.7.1 p.458)
  igb=5, cut=9999.0,                    ! no cutoff: igb>0 default; GPU GB takes no cutoff (23.7.1 p.459, 24.6.1 p.505)
  ntt=3, gamma_ln=2.0, temp0=300.0, ig=-1,   ! [choice] (23.6.7 p.438-440)
  ntpr=1000, ntwx=1000,                 ! [choice] every 2 ps (24.6.6 p.509)
  ioutfm=1,                             ! NetCDF trajectory (23.6.3 p.435)
 /
```

```
pmemd.cuda -O -i gb_test.in -o gb_test.out -p protein_gb.parm7 -c protein_gb.rst7 \
    -r gb_test.rst7 -x gb_test.nc
```

Values marked [choice] are typical settings, not manual defaults.
