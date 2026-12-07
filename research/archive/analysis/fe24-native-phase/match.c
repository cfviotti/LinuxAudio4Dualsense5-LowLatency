/* Match short stereo ADC windows against the separate frozen Program channels. */
#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

enum { PERIOD = 49152, WORDS = 2, WINDOW = 4608, STEP = 6, LAG = 18,
       COARSE_RADIUS = 768, FINE_RADIUS = 6, PEAK_CLEARANCE = 36 };

static float source_feature[2][PERIOD * 2];
static float adc_feature[WINDOW];
static float adc[2 * (WINDOW + LAG + STEP)];
static int16_t pcm[2 * PERIOD];

static int wrap(int phase) {
    int index = phase % PERIOD;
    return index < 0 ? index + PERIOD : index;
}

static void build_source(void) {
    for (int branch = 0; branch < 2; ++branch) {
        for (int frame = 0; frame < PERIOD; ++frame) {
            float sum = 0.0f;
            for (int j = 0; j < STEP; ++j)
                sum += pcm[2 * wrap(frame+j) + branch] - pcm[2 * wrap(frame+j-LAG) + branch];
            source_feature[branch][frame] = sum;
            source_feature[branch][frame + PERIOD] = sum;
        }
    }
}

/* The ADC records the Edge on the left and the Deck on the right. */
static void build_adc(int branch) {
    for (int frame = 0; frame < WINDOW; ++frame) {
        float sum = 0.0f;
        for (int j = 0; j < STEP; ++j)
            sum += adc[2 * (frame+j+LAG) + 1 - branch] - adc[2 * (frame+j) + 1 - branch];
        adc_feature[frame] = sum;
    }
}

static double energy(int stride) {
    double result = 0.0;
    for (int frame = 0; frame < WINDOW; frame += stride) {
        float value = adc_feature[frame];
        result += value * value;
    }
    return result;
}

static double score(int branch, int phase, int stride, double adc_energy) {
    const float *src = &source_feature[branch][wrap(phase)];
    double dot = 0.0, source_energy = 0.0;
    for (int frame = 0; frame < WINDOW; frame += stride) {
        float value = src[frame];
        dot += value * adc_feature[frame];
        source_energy += value * value;
    }
    return source_energy > 0 && adc_energy > 0 ? dot / sqrt(source_energy * adc_energy) : -1.0;
}

static void match(int branch, int anchor) {
    build_adc(branch);
    double coarse[2 * COARSE_RADIUS / STEP + 1];
    double best = -2.0;
    int offset = 0;
    double coarse_energy = energy(STEP);
    for (int lag = -COARSE_RADIUS; lag <= COARSE_RADIUS; lag += STEP) {
        double value = score(branch, anchor + lag, STEP, coarse_energy);
        coarse[(lag + COARSE_RADIUS) / STEP] = value;
        if (value > best) {
            best = value;
            offset = lag;
        }
    }
    double runner = -1.0;
    for (int lag = -COARSE_RADIUS; lag <= COARSE_RADIUS; lag += STEP) {
        if (abs(lag - offset) >= PEAK_CLEARANCE && coarse[(lag + COARSE_RADIUS) / STEP] > runner)
            runner = coarse[(lag + COARSE_RADIUS) / STEP];
    }
    best = -2.0;
    int refined = offset;
    double full_energy = energy(1);
    for (int lag = offset - FINE_RADIUS; lag <= offset + FINE_RADIUS; ++lag) {
        double value = score(branch, anchor + lag, 1, full_energy);
        if (value > best) {
            best = value;
            refined = lag;
        }
    }
    int valid = isfinite(best) && isfinite(runner) && best >= 0.25 &&
                runner < 0.94 * coarse[(offset + COARSE_RADIUS) / STEP] &&
                abs(refined) < COARSE_RADIUS - FINE_RADIUS;
    printf(",%d,%d,%.5f,%.5f", valid, wrap(anchor + refined), best, runner);
}

int main(int argc, char **argv) {
    if (argc != 3) return 79;
    FILE *source = fopen(argv[1], "rb");
    FILE *capture = fopen(argv[2], "rb");
    if (!source || !capture || fread(pcm, sizeof(pcm), 1, source) != 1 || fgetc(source) != EOF)
        return 1;
    fclose(source);
    build_source();
    uint32_t frame = 0, previous = 0;
    int deck = 0, edge = 0, fields = 0;
    unsigned rows = 0;
    printf("frame,deck_valid,deck_source,deck_peak,deck_runner,edge_valid,edge_source,edge_peak,edge_runner\n");
    while ((fields = scanf("%" SCNu32 " %d %d", &frame, &deck, &edge)) == 3) {
        if (frame < LAG || frame >= 48000u * 495u || (rows && frame <= previous) ||
                deck < 0 || deck >= PERIOD || edge < 0 || edge >= PERIOD ||
                fseeko(capture, (off_t)(frame - LAG) * 8, SEEK_SET) ||
                fread(adc, sizeof(adc), 1, capture) != 1)
            return 1;
        printf("%" PRIu32, frame);
        match(0, deck);
        match(1, edge);
        puts("");
        previous = frame;
        ++rows;
    }
    if (fields != EOF || ferror(stdin) || ferror(capture) || rows == 0) return 1;
    printf("# rows=%u\n", rows);
    return fclose(capture) || fflush(stdout) ? 1 : 0;
}
