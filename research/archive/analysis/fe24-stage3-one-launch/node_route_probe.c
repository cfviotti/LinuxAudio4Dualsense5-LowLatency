/* Isolated research probe. Never point this program at the host graph. */
#include <pipewire/pipewire.h>
#include <spa/param/props.h>
#include <spa/pod/builder.h>
#include <spa/pod/iter.h>
#include <spa/utils/result.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define NAME "stage3-owned-program"
enum stage { INITIAL, BOUND_FENCE, ENUM_INITIAL, IDLE, FENCE, SET_FENCE, ENUM_SET };
struct state;
struct link_watch {
    struct state *owner;
    uint32_t id;
    char serial[32], output[16], input[16];
    struct pw_link *proxy;
    struct spa_hook proxy_hook, info_hook;
    bool bound, active;
};
struct port_watch { uint32_t id; char serial[32]; bool seen; };
struct state {
    struct pw_main_loop *loop;
    struct pw_core *core;
    struct pw_registry *registry;
    struct pw_node *node;
    struct link_watch links[2];
    struct port_watch ports[4];
    struct spa_hook core_hook, registry_hook, proxy_hook, node_hook;
    uint32_t target;
    char serial[32];
    enum stage stage;
    int sync_seq, enum_seq;
    bool bound, removed, failed, mute_seen, muted, want, fenced, enum_done;
};
static void fail(struct state *s, const char *reason) {
    if (!s->failed) fprintf(stderr, "FAIL %s\n", reason);
    s->failed = true;
    pw_main_loop_quit(s->loop);
}
static bool match(const struct spa_dict *props, const char *key, const char *value) {
    const char *found = props ? spa_dict_lookup(props, key) : NULL;
    return found && strcmp(found, value) == 0;
}
static void sync_stage(struct state *s, enum stage stage) {
    int seq = pw_core_sync(s->core, PW_ID_CORE, 0);
    if (seq < 0) { fail(s, "sync-request"); return; }
    s->stage = stage;
    s->sync_seq = seq;
}
static void enumerate(struct state *s, enum stage stage) {
    s->mute_seen = false;
    s->enum_done = false;
    int seq = pw_node_enum_params(s->node, 0, SPA_PARAM_Props, 0, 1, NULL);
    if (seq < 0 || !SPA_RESULT_IS_ASYNC(seq)) {
        fail(s, "enum-request"); return;
    }
    s->enum_seq = seq;
    sync_stage(s, stage);
}
static void finish_enum(struct state *s) {
    if (!s->enum_done || !s->mute_seen || s->failed) return;
    if (s->stage == ENUM_INITIAL) {
        if (s->muted) { fail(s, "initial-mute-already-set"); return; }
        s->stage = IDLE;
        puts("READY");
    } else if (s->stage == ENUM_SET) {
        if (s->muted != s->want) { fail(s, "mute-readback"); return; }
        s->stage = IDLE;
        puts(s->want ? "MUTED" : "UNMUTED");
    } else {
        fail(s, "unexpected-enum");
    }
}
static void node_param(void *data, int seq, uint32_t id, uint32_t index,
                       uint32_t next, const struct spa_pod *param) {
    struct state *s = data;
    (void)index; (void)next;
    fprintf(stderr, "PRIVATE_PARAM seq=%d wanted=%d id=%u\n", seq, s->enum_seq, id);
    if (seq != s->enum_seq || id != SPA_PARAM_Props || !param) return;
    const struct spa_pod_prop *p = spa_pod_find_prop(param, NULL, SPA_PROP_mute);
    bool value;
    if (!p || spa_pod_get_bool(&p->value, &value) < 0 || s->mute_seen) {
        fail(s, "mute-props"); return;
    }
    s->mute_seen = true;
    s->muted = value;
    finish_enum(s);
}
static const struct pw_node_events node_events = {
    PW_VERSION_NODE_EVENTS, .param = node_param,
};
static void proxy_bound_props(void *data, uint32_t id, const struct spa_dict *props) {
    struct state *s = data;
    if (id != s->target || !match(props, PW_KEY_OBJECT_SERIAL, s->serial) ||
        !match(props, PW_KEY_NODE_NAME, NAME) || s->bound) {
        fail(s, "bound-identity"); return;
    }
    s->bound = true;
}
static void proxy_removed(void *data) {
    struct state *s = data;
    s->removed = true;
    fail(s, "target-removed");
}
static void proxy_error(void *data, int seq, int res, const char *message) {
    (void)seq; (void)res; (void)message;
    fail(data, "proxy-error");
}
static const struct pw_proxy_events proxy_events = {
    PW_VERSION_PROXY_EVENTS, .removed = proxy_removed,
    .error = proxy_error, .bound_props = proxy_bound_props,
};
static void link_bound(void *data, uint32_t id, const struct spa_dict *props) {
    struct link_watch *w = data;
    if (id != w->id || w->bound || !match(props, PW_KEY_OBJECT_SERIAL, w->serial) ||
        !match(props, PW_KEY_LINK_OUTPUT_PORT, w->output) ||
        !match(props, PW_KEY_LINK_INPUT_PORT, w->input)) {
        fail(w->owner, "link-bound-identity"); return;
    }
    w->bound = true;
}
static void link_removed(void *data) {
    struct link_watch *w = data;
    fail(w->owner, "link-removed");
}
static void link_error(void *data, int seq, int res, const char *message) {
    struct link_watch *w = data;
    (void)seq; (void)res; (void)message;
    fail(w->owner, "link-proxy-error");
}
static const struct pw_proxy_events link_proxy_events = {
    PW_VERSION_PROXY_EVENTS, .removed = link_removed, .error = link_error,
    .bound_props = link_bound,
};
static void link_info(void *data, const struct pw_link_info *info) {
    struct link_watch *w = data;
    if (info->id != w->id) { fail(w->owner, "link-info-identity"); return; }
    if (info->change_mask & PW_LINK_CHANGE_MASK_STATE) {
        w->active = info->state == PW_LINK_STATE_ACTIVE;
        if (w->owner->stage >= ENUM_INITIAL && !w->active)
            fail(w->owner, "link-not-active");
    }
}
static const struct pw_link_events link_events = {
    PW_VERSION_LINK_EVENTS, .info = link_info,
};
static void global(void *data, uint32_t id, uint32_t permissions, const char *type,
                   uint32_t version, const struct spa_dict *props) {
    struct state *s = data;
    (void)permissions;
    for (unsigned i = 0; i < 4; i++) {
        struct port_watch *p = &s->ports[i];
        if (id != p->id) continue;
        if (p->seen || strcmp(type, PW_TYPE_INTERFACE_Port) ||
            !match(props, PW_KEY_OBJECT_SERIAL, p->serial) ||
            !match(props, PW_KEY_PORT_DIRECTION, i % 2 == 0 ? "out" : "in")) {
            fail(s, "port-identity"); return;
        }
        if ((i == 0 || i == 2)) {
            char owner[16];
            snprintf(owner, sizeof(owner), "%u", s->target);
            if (!match(props, PW_KEY_NODE_ID, owner)) { fail(s, "output-port-owner"); return; }
        }
        p->seen = true;
        return;
    }
    if (!strcmp(type, PW_TYPE_INTERFACE_Link)) {
        char owner[16];
        snprintf(owner, sizeof(owner), "%u", s->target);
        if (!props || !spa_dict_lookup(props, PW_KEY_LINK_OUTPUT_NODE)) {
            fail(s, "link-attribution-unknown"); return;
        }
        bool from_target = match(props, PW_KEY_LINK_OUTPUT_NODE, owner);
        for (unsigned i = 0; i < 2; i++) {
            struct link_watch *w = &s->links[i];
            if (id != w->id) continue;
            if (w->proxy || !from_target || !match(props, PW_KEY_OBJECT_SERIAL, w->serial) ||
                !match(props, PW_KEY_LINK_OUTPUT_PORT, w->output) ||
                !match(props, PW_KEY_LINK_INPUT_PORT, w->input)) {
                fail(s, "link-registry-identity"); return;
            }
            uint32_t v = version < PW_VERSION_LINK ? version : PW_VERSION_LINK;
            w->proxy = pw_registry_bind(s->registry, id, PW_TYPE_INTERFACE_Link, v, 0);
            if (!w->proxy) { fail(s, "link-bind-request"); return; }
            pw_proxy_add_listener((struct pw_proxy *)w->proxy, &w->proxy_hook, &link_proxy_events, w);
            if (pw_link_add_listener(w->proxy, &w->info_hook, &link_events, w) < 0)
                fail(s, "link-listener");
            return;
        }
        if (from_target) fail(s, "unexpected-output-link");
        return;
    }
    if (id != s->target) return;
    if (s->node || strcmp(type, PW_TYPE_INTERFACE_Node) != 0 ||
        !match(props, PW_KEY_OBJECT_SERIAL, s->serial) ||
        !match(props, PW_KEY_NODE_NAME, NAME)) {
        fail(s, "registry-identity"); return;
    }
    uint32_t v = version < PW_VERSION_NODE ? version : PW_VERSION_NODE;
    s->node = pw_registry_bind(s->registry, id, PW_TYPE_INTERFACE_Node, v, 0);
    if (!s->node) { fail(s, "bind-request"); return; }
    pw_proxy_add_listener((struct pw_proxy *)s->node, &s->proxy_hook, &proxy_events, s);
    if (pw_node_add_listener(s->node, &s->node_hook, &node_events, s) < 0)
        fail(s, "node-listener");
}
static void global_remove(void *data, uint32_t id) {
    struct state *s = data;
    if (id == s->target) { s->removed = true; fail(s, "global-removed"); return; }
    for (unsigned i = 0; i < 4; i++) if (id == s->ports[i].id) { fail(s, "port-removed"); return; }
    for (unsigned i = 0; i < 2; i++) if (id == s->links[i].id) { fail(s, "link-global-removed"); return; }
}
static const struct pw_registry_events registry_events = {
    PW_VERSION_REGISTRY_EVENTS, .global = global, .global_remove = global_remove,
};
static void done(void *data, uint32_t id, int seq) {
    struct state *s = data;
    if (id != PW_ID_CORE || seq != s->sync_seq || s->failed) return;
    switch (s->stage) {
    case INITIAL:
        if (!s->node) { fail(s, "target-not-found"); return; }
        sync_stage(s, BOUND_FENCE);
        break;
    case BOUND_FENCE:
        if (!s->bound || s->removed) { fail(s, "bound-properties-unavailable"); return; }
        for (unsigned i = 0; i < 4; i++) if (!s->ports[i].seen) { fail(s, "port-missing"); return; }
        for (unsigned i = 0; i < 2; i++)
            if (!s->links[i].bound || !s->links[i].active) { fail(s, "link-unready"); return; }
        enumerate(s, ENUM_INITIAL);
        break;
    case ENUM_INITIAL:
        s->enum_done = true;
        finish_enum(s);
        break;
    case FENCE:
        s->fenced = true;
        s->stage = IDLE;
        puts("FENCE");
        break;
    case SET_FENCE:
        enumerate(s, ENUM_SET);
        break;
    case ENUM_SET:
        s->enum_done = true;
        finish_enum(s);
        break;
    default: fail(s, "unexpected-sync");
    }
}
static void core_error(void *data, uint32_t id, int seq, int res, const char *message) {
    (void)id; (void)seq; (void)res; (void)message;
    fail(data, "core-error");
}
static const struct pw_core_events core_events = {
    PW_VERSION_CORE_EVENTS, .done = done, .error = core_error,
};
static void input(void *data, int fd, uint32_t mask) {
    struct state *s = data;
    char cmd;
    if (!(mask & SPA_IO_IN) || read(fd, &cmd, 1) != 1) { fail(s, "input-closed"); return; }
    if (s->stage != IDLE || s->removed || !s->bound) { fail(s, "not-ready"); return; }
    if (cmd == 'F') { sync_stage(s, FENCE); return; }
    if (cmd == 'Q') {
        if (s->muted) { fail(s, "exit-muted"); return; }
        puts("EXIT"); pw_main_loop_quit(s->loop); return;
    }
    if ((cmd != 'M' && cmd != 'U') || (cmd == 'M') == s->muted) {
        fail(s, "command-or-state"); return;
    }
    if (!s->fenced) { fail(s, "missing-fence"); return; }
    s->fenced = false;
    uint8_t buffer[256];
    struct spa_pod_builder b = SPA_POD_BUILDER_INIT(buffer, sizeof(buffer));
    s->want = cmd == 'M';
    const struct spa_pod *p = spa_pod_builder_add_object(&b,
        SPA_TYPE_OBJECT_Props, SPA_PARAM_Props, SPA_PROP_mute, SPA_POD_Bool(s->want));
    if (!p || pw_node_set_param(s->node, SPA_PARAM_Props, 0, p) < 0) {
        fail(s, "set-request"); return;
    }
    sync_stage(s, SET_FENCE);
}
static void timeout(void *data, uint64_t expirations) {
    (void)expirations; fail(data, "timeout");
}
static bool private_environment(void) {
    const char *marker = getenv("EDGE_STAGE3_PRIVATE_GRAPH");
    const char *runtime = getenv("XDG_RUNTIME_DIR");
    const char *remote = getenv("PIPEWIRE_REMOTE");
    return access("/run/.containerenv", F_OK) == 0 && marker && !strcmp(marker, "1") &&
        runtime && !strcmp(runtime, "/scratch/pw") && remote && !strcmp(remote, "pipewire-0");
}
static bool number_id(const char *value, uint32_t *out) {
    if (!value[0]) return false;
    for (const char *p = value; *p; p++) if (*p < '0' || *p > '9') return false;
    char *end;
    errno = 0;
    unsigned long n = strtoul(value, &end, 10);
    if (errno || *end || n == 0 || n >= UINT32_MAX) return false;
    *out = (uint32_t)n;
    return true;
}
static bool serial_string(const char *value, char out[32]) {
    if (!value[0] || strlen(value) >= 32) return false;
    for (const char *p = value; *p; p++) if (*p < '0' || *p > '9') return false;
    snprintf(out, 32, "%s", value);
    return true;
}
int main(int argc, char **argv) {
    if (!private_environment() || argc != 15) return 79;
    struct state s = { .stage = INITIAL };
    if (!number_id(argv[1], &s.target) || !serial_string(argv[2], s.serial)) return 79;
    uint32_t ids[7] = {s.target};
    for (unsigned i = 0; i < 2; i++) {
        unsigned base = 3 + 6 * i;
        struct link_watch *link = &s.links[i];
        struct port_watch *output = &s.ports[2 * i];
        struct port_watch *input = &s.ports[2 * i + 1];
        link->owner = &s;
        if (!number_id(argv[base], &link->id) || !serial_string(argv[base + 1], link->serial) ||
            !number_id(argv[base + 2], &output->id) || !serial_string(argv[base + 3], output->serial) ||
            !number_id(argv[base + 4], &input->id) || !serial_string(argv[base + 5], input->serial))
            return 79;
        ids[1 + 3 * i] = link->id;
        ids[2 + 3 * i] = output->id;
        ids[3 + 3 * i] = input->id;
        snprintf(link->output, sizeof(link->output), "%u", output->id);
        snprintf(link->input, sizeof(link->input), "%u", input->id);
    }
    for (unsigned i = 0; i < 7; i++)
        for (unsigned j = i + 1; j < 7; j++) if (ids[i] == ids[j]) return 79;
    setvbuf(stdout, NULL, _IOLBF, 0);
    pw_init(NULL, NULL);
    s.loop = pw_main_loop_new(NULL);
    if (!s.loop) return 2;
    struct pw_loop *loop = pw_main_loop_get_loop(s.loop);
    struct pw_context *context = pw_context_new(loop, NULL, 0);
    if (!context) return 2;
    s.core = pw_context_connect(context, NULL, 0);
    if (!s.core) return 2;
    pw_core_add_listener(s.core, &s.core_hook, &core_events, &s);
    s.registry = pw_core_get_registry(s.core, PW_VERSION_REGISTRY, 0);
    if (!s.registry) return 2;
    pw_registry_add_listener(s.registry, &s.registry_hook, &registry_events, &s);
    if (!pw_loop_add_io(loop, STDIN_FILENO, SPA_IO_IN | SPA_IO_HUP | SPA_IO_ERR, false, input, &s)) return 2;
    struct spa_source *timer = pw_loop_add_timer(loop, timeout, &s);
    struct timespec limit = { .tv_sec = 20 };
    if (!timer || pw_loop_update_timer(loop, timer, &limit, NULL, false) < 0) return 2;
    sync_stage(&s, INITIAL);
    if (!s.failed) pw_main_loop_run(s.loop);
    for (unsigned i = 0; i < 2; i++)
        if (s.links[i].proxy) pw_proxy_destroy((struct pw_proxy *)s.links[i].proxy);
    if (s.node) pw_proxy_destroy((struct pw_proxy *)s.node);
    pw_proxy_destroy((struct pw_proxy *)s.registry);
    pw_core_disconnect(s.core);
    pw_context_destroy(context);
    pw_main_loop_destroy(s.loop);
    pw_deinit();
    return s.failed ? 1 : 0;
}
