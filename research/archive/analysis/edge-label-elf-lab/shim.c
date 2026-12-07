/* Synthetic fake endpoint only; the current pinned binary requires NUL in n. */
#include "../linuxaudio-edge-lab/fakehid.c"
#include <linux/hidraw.h>
#include <sys/ioctl.h>
#include <sys/stat.h>

int fstat(int fd, struct stat *st) {
    if (fd == atomic_load(&fake_fd)) {
        memset(st, 0, sizeof(*st)); st->st_mode = S_IFCHR | 0600; return 0;
    }
    return ((int (*)(int,struct stat *))dlsym(RTLD_NEXT,"fstat"))(fd,st);
}
int ioctl(int fd, unsigned long request, ...) {
    va_list ap; va_start(ap,request); void *arg = va_arg(ap,void *); va_end(ap);
    if (fd == atomic_load(&fake_fd)) {
        if (request == HIDIOCGRAWINFO) {
            struct hidraw_devinfo *info = arg;
            info->bustype = 5; info->vendor = 0x054c; info->product = 0x0df2;
            return 0;
        }
        if (request == HIDIOCGRAWUNIQ(256)) {
            const char *mac = "00:11:22:33:44:55";
            strcpy(arg, mac); return strlen(mac) + 1;
        }
        errno = EINVAL; return -1;
    }
    return ((int (*)(int,unsigned long,...))dlsym(RTLD_NEXT,"ioctl"))(fd,request,arg);
}
