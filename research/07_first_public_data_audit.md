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

## Completed download follow-up

The local copy was completed and rescanned on 12 December 2026. Site A now has
20,336 valid records and 790,215 rows, including 1,790 records and 17,136 rows
with a positive challenge label. Site B remains at 20,000 valid records and
761,995 rows, including 1,142 positive-label records and 10,780 positive-label
rows. No malformed files or within-site normalized duplicate groups were found.

The frozen local manifest assigns 14,257 records / 556,515 rows to A train,
3,100 records / 118,851 rows to A tune, 2,979 records / 114,849 rows to A
calibration, and 19,978 adult records / 761,246 rows to B external test.
The 22 under-18 B records are excluded. The manifest and full aggregate audit
are stored under ignored `.local_data/`; neither is committed.

**Data gate: passed. Training gate: pending sufficient memory or a verified
streaming trainer.** The existing trainer's 522-feature float64 input matrix for
556,515 rows requires approximately 2.16 GiB before preprocessing copies and
optimizer memory. Its default 100,000-row limit rejected the full split without
producing a model. Available RAM during the attempt was about 842 MiB. No model
fit or predictive result is reported.
