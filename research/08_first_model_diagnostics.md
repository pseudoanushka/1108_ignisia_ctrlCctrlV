# 8. First streaming logistic fit: development diagnostics

The first full-data streaming fit completed on 14,257 site A training records,
556,515 rows, and 11,962 positive challenge-label rows. Its artifact was bound
to the frozen manifest and passed schema and finite-coefficient checks.

The reserved calibration split contained 2,979 records and 114,849 rows. A
monotone sigmoid fit completed, but independent site A tune evaluation exposed
severe probability saturation: 117,003 / 118,851 raw tune probabilities were
below 1e-12. Record-balanced tune AUROC was 0.6824 before calibration and
0.5118 after; average precision was 0.0904 before and 0.0400 after. Many
probabilities became ties under the calibrator's clipping rule.

The first optimizer used an automatic learning rate and unbounded standardized
features. This is a development-stage failure. The model and calibrator must not
be advanced to the locked site B evaluation. The streaming trainer was revised
to use bounded standardized features and a fixed smaller learning rate; its
result requires a new full fit, reserved calibration, and independent tune check.
No site B predictions or model performance results were generated.
