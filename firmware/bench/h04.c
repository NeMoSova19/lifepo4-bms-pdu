/* Offline bench monitor. No GPIO, protection writes, WWDT service or startup code from the SDK. */
#include <stdint.h>
#include <stdbool.h>

struct evidence {
    uint32_t last_edge, last_sample;
    bool started, previous, changed, low;
};
struct snapshot {
    uint8_t cause, fault, state, counter;
};
typedef bool (*read_fn)(uint8_t, uint8_t *);

/* Input samples are from the same observation epoch. Times are illustrative ms.
 * Missing, stuck or stale channels cannot be repaired by an asserted READY. */
bool qualify(struct evidence *s, uint32_t now, bool sample_ok, bool power,
             bool beat, bool ready)
{
    if (!sample_ok || !power || (s->started && now - s->last_sample > 25u))
        *s = (struct evidence){0};
    if (!sample_ok || !power)
        return false;
    if (!s->started) {
        s->started = true;
        s->previous = beat;
        s->last_edge = now;
    }
    s->last_sample = now;
    if (now - s->last_edge >= 100u) {
        s->changed = false;
        s->low = false;
        s->last_edge = now;
    }
    bool edge = beat != s->previous;
    if (edge) {
        s->last_edge = now;
        s->changed = true;
    }
    s->previous = beat;
    if (!ready)
        s->low = true;
    return s->low && s->changed && ready;
}

/* Snapshot is diagnostic only. The caller must discard results on failed reads.
 * A timeout must come from the verified transport. No busy waits in this layer. */
bool capture(read_fn read, volatile struct snapshot *out)
{
    struct snapshot v;
    *out = (struct snapshot){0};
    if (!read || !read(0x07, &v.cause) || !read(0x1a, &v.fault) ||
        !read(0x1b, &v.state) || !read(0x43, &v.counter))
        return false;
    *out = v;
    return true;
}

#ifdef H04_SYNTHETIC
static unsigned pos, fail_at;
volatile struct snapshot sample;
volatile uint32_t result;
static bool mock(uint8_t addr, uint8_t *dst)
{
    static const uint8_t expected[] = {7, 26, 27, 67};
    if (pos >= 4 || addr != expected[pos] || pos == fail_at)
        return false;
    *dst = (uint8_t)(4 + pos++);
    return true;
}

static uint32_t checks(void)
{
    struct evidence s = {0};
    if (qualify(&s, 0, true, true, false, true)) return 1;
    if (qualify(&s, 10, true, true, true, true)) return 2;
    if (qualify(&s, 20, true, true, true, false)) return 3;
    if (!qualify(&s, 30, true, true, false, true)) return 4;
    for (unsigned i = 40; i < 130; i += 10)
        if (!qualify(&s, i, true, true, false, true)) return 5;
    if (qualify(&s, 130, true, true, false, true)) return 6;
    if (qualify(&s, 140, true, true, true, true)) return 7;
    if (qualify(&s, 150, true, true, true, false)) return 8;
    if (!qualify(&s, 160, true, true, false, true)) return 9;
    if (qualify(&s, 161, true, false, false, true)) return 10;
    if (qualify(&s, 162, false, true, true, true)) return 11;
    if (qualify(&s, 163, true, true, false, false)) return 12;
    if (qualify(&s, 189, true, true, true, true)) return 13;
    if (qualify(&s, 0xfffffff8u, true, true, false, false)) return 14;
    if (!qualify(&s, 6, true, true, true, true)) return 15;
    for (fail_at = 0; fail_at < 4; ++fail_at) {
        pos = 0;
        if (capture(mock, &sample) || sample.cause || sample.fault ||
            sample.state || sample.counter) return 16 + fail_at;
    }
    pos = 0;
    if (!capture(mock, &sample) || sample.cause != 4 || sample.fault != 5 ||
        sample.state != 6 || sample.counter != 7) return 20;
    return 0x4804cafeu;
}

__attribute__((noreturn)) void start(void)
{
    result = checks();
    for (;;) __asm volatile("nop");
}
__attribute__((section(".vectors"), used))
const uintptr_t vectors[] = {0x20008000u, (uintptr_t)start};
#endif
