# MM-GBSA (OBC2) + MM-PBSA with per-residue decomposition

**How the frames work out.** 200 ns at one frame every 10 ps is 20,000 frames, and frame *n* is at *n* × 10 ps. The last 100 ns is frames 10001–20000. Taking every 10th of those (100 ps apart) gives 1000 frames: 10001, 10011, …, 19991.

## 1. Dry complex, receptor and ligand topologies

```bash
ante-MMPBSA.py -p complex_solv.parm7 \
               -c complex.parm7 \
               -r receptor.parm7 \
               -l ligand.parm7 \
               -s ":WAT,Na+,Cl-" \
               -n ":LIG" \
               --radii=mbondi2
```

- `-s ":WAT,Na+,Cl-"` is removed from the solvated topology to make `complex.parm7`. OPC waters are residue `WAT`. Each one's massless extra point (EPW) is part of that residue, so `:WAT` removes all four sites. The same mask goes into `strip_mask` below, so the stripped trajectory matches `complex.parm7` atom for atom.
- `-n ":LIG"` is the ligand mask. LIG is removed from the complex to make `receptor.parm7`, and everything else is removed to make `ligand.parm7`. Give either `-n` or `-m` (the receptor mask), not both.
- `--radii=mbondi2`: GB-OBC2 (`igb=5`) was parameterized with the mbondi2 radius set. This option replaces the radii (tleap's PBRadii setting) in the three dry topologies only. `complex_solv.parm7` is used only for stripping, so its radii don't matter. To check, run `grep -A2 RADIUS_SET complex.parm7`; it should name mbondi2.

## 2. MMPBSA.py input (`mmpbsa.in`)

```
MM-GBSA (igb 5, OBC2) and MM-PBSA at 150 mM, per-residue decomposition (idecomp 2), last 100 ns every 100 ps
&general
  startframe=10001, endframe=20000, interval=10,
  strip_mask=":WAT,Na+,Cl-",
  netcdf=1, verbose=2,
/
&gb
  igb=5, saltcon=0.150,
/
&pb
  istrng=0.150, radiopt=0, inp=2,
  indi=1.0, exdi=80.0, fillratio=4.0, scale=2.0,
/
&decomp
  idecomp=2, dec_verbose=1,
/
```

| Setting | What it does |
|---|---|
| `startframe=10001, endframe=20000, interval=10` | Frame numbers start at 1 and both ends are included. This gives 1000 frames, 100 ps apart, all from the second half of the run. |
| `strip_mask=":WAT,Na+,Cl-"` | Same mask as in ante-MMPBSA.py. MMPBSA.py's default strip mask also covers WAT, Na+ and Cl-, but writing it out keeps the two in sync. |
| `netcdf=1` | Writes the intermediate stripped trajectories as NetCDF instead of ASCII, which is smaller and faster. |
| `verbose=2` | Prints every energy term, including the bonded and 1-4 differences. In a single-trajectory run these must be exactly zero, so they confirm the topologies match. |
| `igb=5` | OBC2 (`igb=2` would be OBC1). |
| `saltcon=0.150` | GB salt concentration, in M. |
| `istrng=0.150` | PB ionic strength. MMPBSA.py takes it in M and converts it to mM for pbsa. Don't write 150. |
| `radiopt=0` | PB uses the mbondi2 radii from the topologies for every atom, protein and LIG alike. With `radiopt=1`, PB would use Tan & Luo PB-optimized radii for standard protein atom types only and keep the topology radii for the GAFF-typed ligand, which mixes two radius sets across the interface. If you prefer that, this is the only value to change. |
| `inp=2, indi=1.0, exdi=80.0, fillratio=4.0, scale=2.0` | MMPBSA.py's defaults, written out: a cavity + dispersion nonpolar model, dielectric 1 inside the solute and 80 outside, and a 0.5 Å grid spacing. |
| `idecomp=2` | Per-residue decomposition, with 1-4 EEL added to EEL and 1-4 VDW added to VDW. (`idecomp=1` would put the 1-4 terms in "internal" instead.) |
| `dec_verbose=1` | Prints each residue's contribution to binding (DELTA) as a total plus side-chain and backbone parts. Use 3 if you also want the complex, receptor and ligand entries. |

To print decomposition results only for the binding site, add a residue list to `&decomp`, for example `print_res="40-60,110-125,301"`. Include the LIG residue number in the list.

## 3. MMPBSA.py command line

```bash
MMPBSA.py -O -i mmpbsa.in \
          -o FINAL_RESULTS_MMPBSA.dat \
          -do FINAL_DECOMP_MMPBSA.dat \
          -eo energies_per_frame.csv \
          -sp complex_solv.parm7 \
          -cp complex.parm7 -rp receptor.parm7 -lp ligand.parm7 \
          -y prod.nc
```

At 1000 frames you will want the MPI version. It splits the frames across ranks and needs mpi4py:

```bash
mpirun -np 16 MMPBSA.py.MPI -O -i mmpbsa.in \
          -o FINAL_RESULTS_MMPBSA.dat \
          -do FINAL_DECOMP_MMPBSA.dat \
          -eo energies_per_frame.csv \
          -sp complex_solv.parm7 \
          -cp complex.parm7 -rp receptor.parm7 -lp ligand.parm7 \
          -y prod.nc
```

Because you pass `-sp` and the solvated `prod.nc`, MMPBSA.py strips the trajectory itself; you don't need to make a dry trajectory first. The outputs are:

- `FINAL_RESULTS_MMPBSA.dat`: the GB and PB binding energies, with complex, receptor and ligand terms.
- `FINAL_DECOMP_MMPBSA.dat`: the per-residue GB and PB blocks, in CSV format by default.
- `energies_per_frame.csv`: the energies for each frame.

If you want per-residue values for every frame, add `-deo decomp_per_frame.csv`. That file is large.

## 4. Before the full run

1. **Frame count.** `cpptraj -p complex_solv.parm7 -y prod.nc -tl` should report 20000 frames. If it reports a different number, change `startframe`/`endframe` so they still cover the second half.
2. **Five-frame test.**
   ```bash
   sed 's/endframe=20000/endframe=10050/' mmpbsa.in > test.in
   MMPBSA.py -O -i test.in -o test_results.dat -do test_decomp.dat \
             -sp complex_solv.parm7 -cp complex.parm7 -rp receptor.parm7 -lp ligand.parm7 \
             -y prod.nc
   ```
   Then check:
   - The header of `test_results.dat` shows the receptor and ligand masks MMPBSA.py worked out. The ligand mask should select only LIG. If it doesn't, set both `receptor_mask` and `ligand_mask` in `&general`.
   - There is no warning about the radius set for igb=5.
   - The bonded and 1-4 differences are zero.
   - How long it took. PB with decomposition takes most of the time, so scale up from this test to choose the number of MPI ranks.
3. **PB nonpolar term in the decomposition.** Look at the PB block of `test_decomp.dat`. Your MMPBSA.py version may refuse PB decomposition with the default two-term nonpolar model, or the PB "Non-Polar Solv." column may be all zeros. In either case, switch `&pb` to the one-term SASA model: `inp=1, cavity_surften=0.00500, cavity_offset=0.000`. If PB decomposition is just too slow, split the work into two runs: one with GB and PB but no `&decomp`, for the totals, and one that decomposes with GB only.
4. **Imaging.** MMPBSA.py does not re-image the trajectory. Trajectories written with the default `iwrap=0` are fine. With `iwrap=1`, the ligand can end up in a different periodic image from the protein. In that case, re-image the whole trajectory first and pass `prod_img.nc` to `-y`. Keep all 20000 frames so the frame numbers above still apply:
   ```bash
   cpptraj -p complex_solv.parm7 <<EOF
   trajin prod.nc
   autoimage
   trajout prod_img.nc netcdf
   run
   EOF
   ```

## 5. Reading the results

- In a single-trajectory run, the bonded and 1-4 terms cancel residue by residue. Each residue's ΔG is therefore the same with `idecomp=1` or `2`. The choice only decides which column the 1-4 energies appear in for the complex, receptor and ligand entries.
- There is no −TΔS term. The totals are effective binding energies, suitable for ranking related ligands rather than as absolute ΔG.
- The "Std. Err. of Mean" column assumes the 1000 frames are independent. Frames 100 ps apart are correlated, so block-average `energies_per_frame.csv` for a realistic error bar.
