#ifndef SEPSIS_LGBM_MODEL_H
#define SEPSIS_LGBM_MODEL_H
#include <stddef.h>
enum { LGBM_FEATURES = 522 };
typedef struct { double raw, calibrated; } lgbm_result;
/* Input is the ordered features.json vector. NaN means missing.
 * Returns zero on success. Invalid inputs leave output unchanged. */
int lgbm_predict_sepsis(const double *features, size_t count, lgbm_result *out);
#endif
