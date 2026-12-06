/* Restrict both translation units to the explicit, volume-only pilot wrapper. */
#include <stdlib.h>
#include <string.h>

int pilot_control_main(int argc, char **argv);
int pilot_five_main(int argc, char **argv);

int main(int argc, char **argv) {
    const char *trial = getenv("EDGE_AUDIO_CODE0_TRIAL");
    const char *geometry = getenv("EDGE_AUDIO_CODE0_GEOMETRY");
    if (!trial || strcmp(trial, "1") || !geometry || argc != 9 ||
        strcmp(argv[8], "--volume-only-state")) return 79;
    if (!strcmp(geometry, "ten")) return pilot_control_main(argc, argv);
    if (!strcmp(geometry, "five")) return pilot_five_main(argc, argv);
    return 79;
}
