# 6. Public-data audit and benchmark gate

The first executable gate is an aggregate audit of the native PhysioNet/CinC 2019
records. `validation/audit.py` validates every direct `.psv` record with the strict
adapter and reports counts, row-hours, missingness, cohort exclusions, positive-label
counts, and malformed-file errors by site. It deliberately omits record identifiers
and patient-level values from the report.

The audit is descriptive, not clinical validation. `SepsisLabel` is retained only as
the challenge's evaluation label; the report does not reinterpret it as an incident
onset time or estimate ICU alert burden. A benchmark run is permitted only after the
audit is archived with the exact source version and inventory hash, and only valid
records pass into the frozen manifest/replay pipeline.

Run it with:

```text
python -m validation.audit --site-a DATA/train --site-b DATA/test --output artifacts/public_data_audit.json
```

An existing output is never overwritten. Invalid records remain visible in the audit
and must be resolved before producing a benchmark manifest.
