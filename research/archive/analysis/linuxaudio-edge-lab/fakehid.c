/* Redirect only a single synthetic device pathname into a private seqpacket socket.
 * This is a report-boundary test double, not a Linux hidraw/UHID implementation. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdint.h>
#include <poll.h>
#include <sys/uio.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

static _Atomic int fake_fd = -1;
static _Atomic unsigned audio_writes;
static _Atomic unsigned fake_opens;
static unsigned stall_at, stall_ms;

/* The private test must fail immediately if the application attempts to
 * consume/poll synthetic HID input. This intercepts libc calls on the one fake
 * descriptor, not direct syscalls, io_uring or kernel-side report processing. */
static void reject_input(int fd) {
    if (fd == atomic_load(&fake_fd)) {
        static const char msg[] = "SYNTHETIC_HID_INPUT_ATTEMPT\n";
        ssize_t (*real_write)(int,const void *,size_t)=dlsym(RTLD_NEXT,"write");
        real_write(2,msg,sizeof(msg)-1);
        _exit(88);
    }
}
ssize_t read(int fd, void *buf, size_t n) {
    reject_input(fd);
    return ((ssize_t (*)(int,void *,size_t))dlsym(RTLD_NEXT,"read"))(fd,buf,n);
}
ssize_t readv(int fd, const struct iovec *v, int n) {
    reject_input(fd);
    return ((ssize_t (*)(int,const struct iovec *,int))dlsym(RTLD_NEXT,"readv"))(fd,v,n);
}
ssize_t recv(int fd, void *buf, size_t n, int flags) {
    reject_input(fd);
    return ((ssize_t (*)(int,void *,size_t,int))dlsym(RTLD_NEXT,"recv"))(fd,buf,n,flags);
}
ssize_t recvfrom(int fd, void *buf, size_t n, int flags, struct sockaddr *addr, socklen_t *alen) {
    reject_input(fd);
    return ((ssize_t (*)(int,void *,size_t,int,struct sockaddr *,socklen_t *))dlsym(RTLD_NEXT,"recvfrom"))(fd,buf,n,flags,addr,alen);
}
ssize_t recvmsg(int fd, struct msghdr *msg, int flags) {
    reject_input(fd);
    return ((ssize_t (*)(int,struct msghdr *,int))dlsym(RTLD_NEXT,"recvmsg"))(fd,msg,flags);
}
int poll(struct pollfd *fds, nfds_t n, int timeout) {
    for (nfds_t i=0;i<n;i++) reject_input(fds[i].fd);
    return ((int (*)(struct pollfd *,nfds_t,int))dlsym(RTLD_NEXT,"poll"))(fds,n,timeout);
}

static int fake(const char *path) {
    if (strcmp(path, "/dev/hidraw199") != 0) return -2;
    unsigned attempt = atomic_fetch_add(&fake_opens, 1) + 1;
    if (attempt == 2 && getenv("EDGE_FAKE_FAIL_SECOND_OPEN")) {
        errno = EACCES;
        return -1;
    }
    const char *sock = getenv("EDGE_PRIVATE_HID_SOCKET");
    struct sockaddr_un addr = { .sun_family = AF_UNIX };
    if (!sock || strlen(sock) >= sizeof(addr.sun_path)) { errno = EINVAL; return -1; }
    strcpy(addr.sun_path, sock);
    int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
    if (fd < 0) return -1;
    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) < 0) {
        int err = errno; close(fd); errno = err; return -1;
    }
    const char *at = getenv("EDGE_FAKE_STALL_AT");
    const char *ms = getenv("EDGE_FAKE_STALL_MS");
    if (at && ms) {
        stall_at = (unsigned)strtoul(at, NULL, 10);
        stall_ms = (unsigned)strtoul(ms, NULL, 10);
        if (stall_ms > 1000) stall_ms = 1000;
    }
    atomic_store(&fake_fd, fd);
    return fd;
}

/* Only the named synthetic report endpoint is stalled; this is not a model of
 * the real hidraw, UHID, Bluetooth or physical controller behavior. */
ssize_t write(int fd, const void *buf, size_t len) {
    ssize_t (*real_write)(int, const void *, size_t) = dlsym(RTLD_NEXT, "write");
    if (fd == atomic_load(&fake_fd) && buf &&
        ((len == 78 && getenv("FAKE_SHORT_SETUP")) ||
         (len == 398 && getenv("FAKE_SHORT_AUDIO")))) return len - 1;
    if (fd == atomic_load(&fake_fd) && buf &&
        ((len == 78 && getenv("FAKE_FAIL_SETUP")) ||
         (len == 398 && getenv("FAKE_FAIL_AUDIO")))) { errno = EIO; return -1; }
    if (stall_at && stall_ms && fd == atomic_load(&fake_fd) && buf &&
        ((len == 398 && ((const uint8_t *)buf)[0] == 0x36) ||
         (len == 334 && ((const uint8_t *)buf)[0] == 0x35) ||
         (len == 547 && ((const uint8_t *)buf)[0] == 0x39)) &&
        atomic_fetch_add(&audio_writes, 1) + 1 == stall_at) {
        static const char msg[] = "FAKE_WRITE_STALL_STARTED\n";
        real_write(2, msg, sizeof(msg) - 1);
        struct timespec remaining = { .tv_sec = stall_ms / 1000,
                                      .tv_nsec = (stall_ms % 1000) * 1000000 };
        while (nanosleep(&remaining, &remaining) < 0 && errno == EINTR) {}
    }
    return real_write(fd, buf, len);
}
static mode_t getmode(int flags, va_list args) {
    return ((flags & O_CREAT) || ((flags & O_TMPFILE) == O_TMPFILE)) ? va_arg(args, int) : 0;
}
#define WRAP_OPEN(name) \
int name(const char *path, int flags, ...) { \
    va_list ap; va_start(ap, flags); mode_t mode = getmode(flags, ap); va_end(ap); \
    int fd = fake(path); if (fd != -2) return fd; \
    int (*real_fn)(const char *, int, ...) = dlsym(RTLD_NEXT, #name); \
    return real_fn(path, flags, mode); \
}
#define WRAP_OPENAT(name) \
int name(int dir, const char *path, int flags, ...) { \
    va_list ap; va_start(ap, flags); mode_t mode = getmode(flags, ap); va_end(ap); \
    int fd = fake(path); if (fd != -2) return fd; \
    int (*real_fn)(int, const char *, int, ...) = dlsym(RTLD_NEXT, #name); \
    return real_fn(dir, path, flags, mode); \
}
WRAP_OPEN(open)
WRAP_OPEN(open64)
WRAP_OPENAT(openat)
WRAP_OPENAT(openat64)
