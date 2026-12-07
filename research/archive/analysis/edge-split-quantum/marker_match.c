/* Offline normalized correlation over one bounded native-ADC marker window. */
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

struct match_result { int lag; double signed_score; double rival_abs; };

int marker_match(const float *signal, size_t n, const float *code, size_t m,
                 size_t first, size_t last, size_t exclusion, struct match_result *out) {
    if (!signal || !code || !out || m < 64 || m > 4096 || n > 3000000 ||
            first > last || last - first > 50000 || last + m > n ||
            exclusion < 1 || exclusion > m) return -1;
    size_t count = last - first + 1;
    double *scores = calloc(count, sizeof(*scores));
    if (!scores) return -2;
    double sumt = 0.0, squaret = 0.0;
    for (size_t j = 0; j < m; ++j) {
        sumt += code[j];
        squaret += (double)code[j] * code[j];
    }
    double meant = sumt / (double)m;
    double energyt = squaret - sumt * meant;
    double sums = 0.0, squares = 0.0;
    for (size_t j = 0; j < m; ++j) {
        sums += signal[first + j];
        squares += (double)signal[first + j] * signal[first + j];
    }
    double best = 0.0;
    size_t best_at = 0;
    for (size_t i = 0; i < count; ++i) {
        size_t lag = first + i;
        double energys = squares - sums * sums / (double)m;
        if (energys > 0.0 && energyt > 0.0) {
            double dot = 0.0;
            for (size_t j = 0; j < m; ++j)
                dot += (double)signal[lag + j] * code[j];
            scores[i] = (dot - meant * sums) / sqrt(energys * energyt);
            if (fabs(scores[i]) > best) { best = fabs(scores[i]); best_at = i; }
        }
        if (i + 1 < count) {
            double old = signal[lag], next = signal[lag + m];
            sums += next - old;
            squares += next * next - old * old;
        }
    }
    double rival = 0.0;
    for (size_t i = 0; i < count; ++i)
        if ((i > best_at ? i - best_at : best_at - i) > exclusion && fabs(scores[i]) > rival)
            rival = fabs(scores[i]);
    out->lag = (int)(first + best_at);
    out->signed_score = scores[best_at];
    out->rival_abs = rival;
    free(scores);
    return best > 0.0 ? 0 : 1;
}
