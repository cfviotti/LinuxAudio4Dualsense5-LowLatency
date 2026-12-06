/* Generated test inputs and AF_UNIX only; no Bluetooth or host audio. */
#define main offline_guarded_main
#include "sample.c"
#undef main
#include <assert.h>

int main(void) {
    char *args[] = {"sample"};
    assert(offline_guarded_main(1, args) == 79);
    int sockets[2];
    assert(socketpair(AF_UNIX, SOCK_DGRAM | SOCK_NONBLOCK, 0, sockets) == 0);
    assert(reject_receives(sockets[0]) == 0);
    assert(reject_receives(sockets[0]) == -1 && errno == EPERM);
    assert(write(sockets[1], "synthetic", 9) == 9);
    char buffer[16];
    assert(read(sockets[0], buffer, sizeof(buffer)) == -1 && errno == EAGAIN);
    close(sockets[0]);
    close(sockets[1]);

    bdaddr_t fake = {0};
    assert(address_line("00:11:22:33:44:55\n", &fake));
    assert(!address_line("00:11:22:33:44:55x\n", &fake));
    assert(bounded_number("8001", MIN_SAMPLES, MAX_SAMPLES) == 8001);
    assert(bounded_number("12001", MIN_SAMPLES, MAX_SAMPLES) == 12001);
    assert(bounded_number("8000", MIN_SAMPLES, MAX_SAMPLES) == -1);
    assert(bounded_number("12002", MIN_SAMPLES, MAX_SAMPLES) == -1);

    struct link_list list = {.dev_id = 5, .conn_num = 1,
        .links = {{.type = ACL_LINK, .state = BT_CONNECTED, .handle = 0x070, .bdaddr = fake}}};
    uint16_t handle = UINT16_MAX;
    assert(lock_to_link(&list, &fake, &handle));
    list.conn_num = 2;
    assert(!lock_to_link(&list, &fake, &handle));
    list.conn_num = 1;
    list.links[0].handle = 0x071;
    assert(!lock_to_link(&list, &fake, &handle));

    struct snapshot a = {.lower_ns = 1, .upper_ns = 2, .tx = UINT32_MAX, .rx = 8447};
    struct snapshot b = {.lower_ns = 5 * SAMPLE_INTERVAL_NS, .upper_ns = 7 * SAMPLE_INTERVAL_NS,
                         .tx = 0, .rx = 8447};
    assert(sane_interval(&a, &b));  /* Long gaps and snapshots are retained, not hidden. */
    b.rx = 0;
    assert(!sane_interval(&a, &b));
    b.rx = 8447;
    b.lower_ns = 1;
    assert(!sane_interval(&a, &b));

    uint64_t next = 0, skipped = 0;
    assert(next_deadline(1000000, 1001000, &next, &skipped));
    assert(next == 2000000 && skipped == 0);
    assert(next_deadline(2000000, 5500000, &next, &skipped));
    assert(next == 6000000 && skipped == 3);
    assert(next_deadline(6000000, 7000000, &next, &skipped));
    assert(next == 8000000 && skipped == 4);
    assert(!next_deadline(UINT64_MAX, 1, &next, &skipped));
    puts("PASS receive lock, identity, counter continuity, observable gaps and skipped deadlines");
    return 0;
}
