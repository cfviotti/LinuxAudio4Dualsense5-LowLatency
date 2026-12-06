/* An unbound, receive-locked HCI metadata socket. No controller commands or packet reads. */
#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <limits.h>
#include <linux/filter.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
#include <bluetooth/bluetooth.h>
#include <bluetooth/hci.h>

#define SAMPLE_INTERVAL_NS 10000000u
#define MIN_SAMPLES 201u
#define MAX_SAMPLES 801u

struct link_list {
    uint16_t dev_id, conn_num;
    struct hci_conn_info links[2];
};
_Static_assert(offsetof(struct link_list, links) == offsetof(struct hci_conn_list_req, conn_info),
               "Bluetooth connection list layout changed");

struct snapshot {
    uint64_t lower_ns, upper_ns;
    uint32_t tx, rx, tx_errors, rx_errors;
};

static int reject_receives(int fd) {
    struct sock_filter drop[] = { BPF_STMT(BPF_RET | BPF_K, 0) };
    struct sock_fprog filter = { .len = 1, .filter = drop };
    int enabled = 1;
    if (setsockopt(fd, SOL_SOCKET, SO_ATTACH_FILTER, &filter, sizeof(filter)) < 0) return -1;
    return setsockopt(fd, SOL_SOCKET, SO_LOCK_FILTER, &enabled, sizeof(enabled));
}

static bool lock_to_link(const struct link_list *list, const bdaddr_t *target, uint16_t *handle) {
    if (list->conn_num != 1) return false;
    const struct hci_conn_info *link = &list->links[0];
    if (link->type != ACL_LINK || link->state != BT_CONNECTED || link->handle > 0x0eff
            || memcmp(&link->bdaddr, target, sizeof(*target))) return false;
    if (*handle != UINT16_MAX && *handle != link->handle) return false;
    *handle = link->handle;
    return true;
}

static int verify_link(int fd, uint16_t adapter, const bdaddr_t *target, uint16_t *handle) {
    struct link_list list = { .dev_id = adapter, .conn_num = 2 };
    int result = ioctl(fd, HCIGETCONNLIST, &list);
    if (!result && (!lock_to_link(&list, target, handle) || list.dev_id != adapter)) {
        errno = ENOTCONN;
        result = -1;
    }
    explicit_bzero(&list, sizeof(list));
    return result;
}

static bool verify_adapter(uint16_t adapter, const char *expected_path) {
    char name[128], device[PATH_MAX], driver[PATH_MAX];
    snprintf(name, sizeof(name), "/sys/class/bluetooth/hci%u/device", adapter);
    if (!realpath(name, device) || strcmp(device, expected_path)) return false;
    snprintf(name, sizeof(name), "/sys/class/bluetooth/hci%u/device/driver", adapter);
    if (!realpath(name, driver)) return false;
    const char *suffix = strrchr(driver, '/');
    return suffix && !strcmp(suffix, "/hci_uart_qca");
}

static uint64_t mono_ns(void) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) < 0) return 0;
    return (uint64_t)now.tv_sec * 1000000000u + (uint64_t)now.tv_nsec;
}

static int snapshot(int fd, uint16_t adapter, struct snapshot *result) {
    struct hci_dev_info info = { .dev_id = adapter };
    uint64_t lower_ns = mono_ns();
    int result_code = ioctl(fd, HCIGETDEVINFO, &info);
    uint64_t upper_ns = mono_ns();
    if (!result_code && (info.dev_id != adapter || (info.type & 15u) != HCI_UART
            || !(info.flags & (1u << HCI_UP)) || !lower_ns || upper_ns < lower_ns)) {
        errno = ENODEV;
        result_code = -1;
    }
    if (!result_code) *result = (struct snapshot){lower_ns, upper_ns, info.stat.acl_tx, info.stat.acl_rx,
                                                info.stat.err_tx, info.stat.err_rx};
    explicit_bzero(&info, sizeof(info));
    return result_code;
}

static bool sane_interval(const struct snapshot *old, const struct snapshot *next) {
    return next->lower_ns >= old->upper_ns && next->upper_ns >= next->lower_ns
        && next->lower_ns - old->upper_ns <= 3 * SAMPLE_INTERVAL_NS
        && next->upper_ns - next->lower_ns <= SAMPLE_INTERVAL_NS
        && (uint32_t)(next->tx - old->tx) <= 4096 && (uint32_t)(next->rx - old->rx) <= 4096
        && (uint32_t)(next->tx_errors - old->tx_errors) <= 4096 && (uint32_t)(next->rx_errors - old->rx_errors) <= 4096;
}

static int bounded_number(const char *text, unsigned min, unsigned max) {
    if (!*text || strspn(text, "0123456789") != strlen(text) || strlen(text) > 5) return -1;
    unsigned value = (unsigned)strtoul(text, NULL, 10);
    return value >= min && value <= max ? (int)value : -1;
}

static int hex(char byte) {
    if (byte >= '0' && byte <= '9') return byte - '0';
    if (byte >= 'a' && byte <= 'f') return byte - 'a' + 10;
    if (byte >= 'A' && byte <= 'F') return byte - 'A' + 10;
    return -1;
}

static bool address_line(const char *line, bdaddr_t *address) {
    if (strlen(line) != 18 || line[17] != '\n') return false;
    for (unsigned i = 0; i < 6; i++) {
        int high = hex(line[3 * i]), low = hex(line[3 * i + 1]);
        if (high < 0 || low < 0 || (i < 5 && line[3 * i + 2] != ':')) return false;
        address->b[5 - i] = (uint8_t)(16 * high + low);
    }
    return true;
}

static int unavailable(const char *stage, int error) {
    fprintf(stderr, "unavailable stage=%s reason=%s\n", stage,
            error == EACCES || error == EPERM ? "permission" : "interface_or_continuity");
    return 1;
}

int main(int argc, char **argv) {
    if (argc != 5 || strcmp(argv[1], "--isolated") || strncmp(argv[3], "/sys/devices/", 13)) return 79;
    int adapter = bounded_number(argv[2], 0, UINT16_MAX);
    int amount = bounded_number(argv[4], MIN_SAMPLES, MAX_SAMPLES);
    if (adapter < 0 || amount < 0 || getuid() == 0 || geteuid() != getuid()) return 79;
    alarm(11);
    if (prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) < 0) return unavailable("private_process", errno);
    char secret[20] = {0};
    bdaddr_t address = {0};
    bool valid = !isatty(STDIN_FILENO) && fgets(secret, sizeof(secret), stdin) && address_line(secret, &address);
    explicit_bzero(secret, sizeof(secret));
    if (!valid || !verify_adapter((uint16_t)adapter, argv[3])) return unavailable("identity", ENODEV);
    int fd = socket(AF_BLUETOOTH, SOCK_RAW | SOCK_CLOEXEC | SOCK_NONBLOCK, BTPROTO_HCI);
    if (fd < 0) return unavailable("metadata_socket", errno);
    const char *failure = "reject_receive_filter";
    int error = 0;
    struct snapshot values[MAX_SAMPLES];
    uint16_t handle = UINT16_MAX;
    if (reject_receives(fd) < 0) error = errno;
    uint64_t target_ns = mono_ns();
    if (!error && !target_ns) { failure = "sample_clock"; error = EIO; }
    for (int index = 0; index < amount && !error; index++, target_ns += SAMPLE_INTERVAL_NS) {
        struct timespec when = { .tv_sec = target_ns / 1000000000u, .tv_nsec = target_ns % 1000000000u };
        failure = "sample_clock";
        do { error = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &when, NULL); } while (error == EINTR);
        if (error) break;
        failure = "adapter_pin";
        if (!verify_adapter((uint16_t)adapter, argv[3])) { error = ENODEV; break; }
        failure = "pinned_link";
        if (verify_link(fd, (uint16_t)adapter, &address, &handle) < 0) { error = errno; break; }
        failure = "adapter_counters";
        if (snapshot(fd, (uint16_t)adapter, &values[index]) < 0) { error = errno; break; }
        failure = "pinned_link";
        if (verify_link(fd, (uint16_t)adapter, &address, &handle) < 0) { error = errno; break; }
        failure = "sample_continuity";
        if (index && !sane_interval(&values[index - 1], &values[index])) error = ERANGE;
    }
    close(fd);
    explicit_bzero(&address, sizeof(address));
    explicit_bzero(&handle, sizeof(handle));
    if (error) return unavailable(failure, error);
    puts("old_before_ns,old_after_ns,new_before_ns,new_after_ns,acl_tx_delta,acl_rx_delta,tx_error_delta,rx_error_delta");
    for (int i = 1; i < amount; i++) {
        const struct snapshot a = values[i - 1], b = values[i];
        printf("%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 "\n",
               a.lower_ns, a.upper_ns, b.lower_ns, b.upper_ns, (uint32_t)(b.tx - a.tx), (uint32_t)(b.rx - a.rx),
               (uint32_t)(b.tx_errors - a.tx_errors), (uint32_t)(b.rx_errors - a.rx_errors));
    }
    printf("# end,rows=%d,period_ns=%u\n", amount - 1, SAMPLE_INTERVAL_NS);
    return ferror(stdout) || fflush(stdout) ? 1 : 0;
}
