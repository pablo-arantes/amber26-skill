# Skill Benchmark: amber-md

**Model**: claude-opus-5-5
**Date**: 2026-12-08T20:37:48Z
**Evals**: covalent-peptide-ncaa, gamd-dual-boost-hmr, mmpbsa-gb-pb-decomp, review-gpu-production-mdin, tleap-protein-dna-mg (1 run each per configuration)

## Summary

| Metric | With Skill | Without Skill | Delta |
|--------|------------|---------------|-------|
| Pass Rate | 100% ± 0% | 83% ± 12% | +0.17 |
| Time | 783.7s ± 398.1s | 1475.2s ± 1268.7s | -691.6s |
| Tokens | 233291 ± 60302 | 181442 ± 86096 | +51849 |

## Notes

- With-skill runs: 2026-12-08, on the skill after the AmberTools 26 template fixes. Without-skill runs are the baselines from 2026-12-05 (iteration 1: tleap, mmpbsa, review, gamd) and 2026-12-06 (iteration 2: covalent), re-used: the prompts are unchanged and a run without the skill does not depend on the skill version.
- Graders: only the tleap case changed since those runs (02 and 03 reworded after the AmberTools 26 data files showed that leaprc.water.opc already loads frcmod.ionslm_126_opc; 09 added for the OL24/ff19SB load order). The tleap baseline was re-graded on those three: 6/9 (it was 5/8). Every other baseline keeps its original grades.
- One run per configuration, so there is no variance estimate; read 44/44 vs 36/44 as indicative.
- Checks that separate the two configurations: tleap 01, 02, 09 (OL24 and its load order with ff19SB, the Li/Merz OPC file name); review 05 (vlimit on GPUs) and 08 (netfrc=0 in &ewald); gamd 03 (ntave about 4 x atoms); covalent 05 and 06 (frcmod.ff19SB_XXX copy, parmchk2 against parm19.dat/frcmod.ff19SB). The mmpbsa case still does not discriminate (7/7 both).
- Time and tokens compare runs from different days, so treat the deltas as rough. The with-skill runs used more tokens on average (about 233k vs 181k: reading the references) and less time mainly because the covalent baseline took 62 min.
- The with-skill tleap run found and cited a manual statement that SKILL.md did not carry at the time of this run: §22.8.1 p.422 says the 12-6-4 ion parameters are incompatible with ff19SB (validated with ff14SB). It chose the 12-6 set for that reason.
- The covalent with-skill run computed the LEaP numbers 124/319 itself (the template example now uses different numbers, 83/260) and noted that the template's hand-made C-CT-S angle is not needed for this adduct (the sulfur sits on a CH2 next to another CH2).