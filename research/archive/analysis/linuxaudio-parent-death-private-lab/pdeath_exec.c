/* Private lab only. Preserve direct-child parent-death handling across exec. */
#define _GNU_SOURCE
#include <sys/prctl.h>
#include <sys/types.h>
#include <unistd.h>
#include <signal.h>
#include <errno.h>
#include <stdlib.h>
#include <stdio.h>
int main(int argc, char **argv) {
    if (argc < 3) return 2;
    char *end = NULL; errno = 0;
    long parent = strtol(argv[1], &end, 10);
    if (errno || !end || *end || parent <= 1 || (long)(pid_t)parent != parent) return 3;
    if (getppid() != (pid_t)parent) return 4;
    if (prctl(PR_SET_PDEATHSIG, SIGKILL) < 0) return 5;
    if (getppid() != (pid_t)parent) return 6;
    execv(argv[2], &argv[2]);
    return 7;
}
