# 7. Initial public data audit (12 December 2026)

Source: [PhysioNet/CinC Challenge 2019, version 1.0.0](https://physionet.org/content/challenge-2019/1.0.0/).
The local data were scanned with `python -m validation.audit` using the unmodified
strict parser. The detailed aggregate JSON is stored locally under `.local_data/`.

| Site | Present / expected PSV files | Valid | Hourly rows | Records with positive challenge label | Positive rows | Adult-cohort exclusions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 20,322 / 20,336 | 20,322 | 789,649 | 1,787 | 17,106 | 0 |
| B | 20,000 / 20,000 | 20,000 | 761,995 | 1,142 | 10,780 | 22 under 18 |

Both sites had zero malformed present records and zero within-site normalized
duplicate groups. The record-length medians were 39 hours for A and 38 hours for B.

**Gate status: blocked.** The 14 missing site A records must be restored and the
audit rerun before freezing a manifest or fitting a model. These are counts for the
current local copy, not benchmark model results. The supplied labels are already
shifted six hours; positive-row counts cannot establish clinical lead time.
