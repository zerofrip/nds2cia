// memprobe: can a 3DS homebrew map memory at the Nintendo DS addresses, run code there, and trap accesses?
// Writes its results to sdmc:/noods/log.txt (the test harness fetches that file) and exits by itself.
#include <3ds.h>
#include <malloc.h>
#include <stdio.h>
#include <string.h>

static FILE *g_log;
#define LOG(...) do { fprintf(g_log, __VA_ARGS__); fflush(g_log); } while (0)

typedef struct { const char *name; u32 addr, size; } Target;
static const Target targets[] = {
    { "itcm-low", 0x00000000, 0x8000 },  { "itcm", 0x01FF8000, 0x8000 },     { "main4m", 0x02000000, 0x400000 },
    { "dtcm-ds", 0x027E0000, 0x4000 },   { "dtcm-twl", 0x02FE0000, 0x4000 },  { "wram", 0x03000000, 0x8000 },
    { "io", 0x04000000, 0x2000 },        { "pltt", 0x05000000, 0x1000 },      { "vram-bg", 0x06000000, 0x80000 },
    { "vram-lcdc", 0x06800000, 0xA4000 }, { "oam", 0x07000000, 0x1000 },      { "main16m-rest", 0x02400000, 0xC00000 },
};
enum { NT = sizeof(targets) / sizeof(targets[0]) };

static Handle g_proc;
static void *backing[NT];

// Exception handling: count data aborts inside [trapLo, trapHi), skip the faulting instruction and resume
extern void restoreRegs(CpuRegisters *regs) __attribute__((noreturn));
static volatile u32 trapLo, trapHi, trapCount, otherCount, lastType, lastFar, lastPc;
static u8 handlerStack[0x4000] __attribute__((aligned(8)));
static volatile int resumeTo;   // 1: skip the instruction; 2: jump to the recovery address
static volatile u32 recoverPc;
static void handler(ERRF_ExceptionInfo *e, CpuRegisters *regs) {
    lastType = e->type; lastFar = e->far; lastPc = regs->pc;
    if (e->type == ERRF_EXCEPTION_DATA_ABORT && e->far >= trapLo && e->far < trapHi) { trapCount++; regs->pc += 4; restoreRegs(regs); }
    otherCount++;
    if (recoverPc) { regs->pc = recoverPc; regs->r[0] = 0xDEAD0000 | (e->type & 0xFF); restoreRegs(regs); }
    for (;;) svcSleepThread(1000000000LL);
}

static u32 callAt(u32 addr) { return ((u32 (*)(void))addr)(); }

// sdmc:/noods/options.txt: "target=N" maps only target N (-1: none), "tests=M" runs the tests in bit mask M
// (1 T1, 2 T2, 4 T3, 8 T4). One step per run, so a hang shows which step caused it.
static int optTarget = 2, optTests = 1;
static void readOptions(void) {
    FILE *f = fopen("sdmc:/noods/options.txt", "r");
    if (!f) return;
    char line[128];
    while (fgets(line, sizeof(line), f)) { sscanf(line, "target=%d", &optTarget); sscanf(line, "tests=%d", &optTests); }
    fclose(f);
}

int main(void) {
    gfxInitDefault();
    consoleInit(GFX_TOP, NULL);
    g_log = fopen("sdmc:/noods/log.txt", "w");
    if (!g_log) { gfxExit(); return 0; }
    readOptions();
    LOG("memprobe 2 target %d tests %d\n", optTarget, optTests);
    Result r = svcDuplicateHandle(&g_proc, CUR_PROCESS_HANDLE);
    LOG("dup handle %08lx\n", r);
    if (optTests & 8) threadOnException(handler, handlerStack + sizeof(handlerStack), WRITE_DATA_TO_HANDLER_STACK);

    // T1: map each DS area, by svcControlMemory ALLOC at the address, else by mirroring heap memory there
    for (int i = 0; i < NT; i++) {
        if (i != optTarget && !(optTarget == 99 && i != 0)) continue;
        const Target *t = &targets[i];
        LOG("T1 %s: start\n", t->name);
        u32 out = 0;
        Result ra = (optTests & 1) ? svcControlMemory(&out, t->addr, 0, t->size, MEMOP_ALLOC, MEMPERM_READ | MEMPERM_WRITE) : -1;
        LOG("T1 %s: alloc %08lx\n", t->name, ra);
        if (R_SUCCEEDED(ra)) {
            svcControlMemory(&out, t->addr, 0, t->size, MEMOP_FREE, 0);
            LOG("T1 %-12s %08lx+%06lx ALLOC ok (freed)\n", t->name, t->addr, t->size);
        }
        void *b = memalign(0x1000, t->size);
        if (!b) { LOG("T1 %-12s no heap\n", t->name); continue; }
        memset(b, 0, t->size);
        LOG("T1 %s: mirror heap %p\n", t->name, b);
        // Measured on the console (2026-12-21): while mapped, the source pages lose their access rights (a read of b is a
        // data abort, permission fault on the page), so after a successful MAP everything goes through the mirror only.
        Result rm = svcControlProcessMemory(g_proc, t->addr, (u32)b, t->size, MEMOP_MAP, MEMPERM_READ | MEMPERM_WRITE);
        LOG("T1 %s: map %08lx\n", t->name, rm);
        int ok = 0;
        if (R_SUCCEEDED(rm)) {
            volatile u32 *m = (volatile u32 *)t->addr;
            m[0] = 0x12345678; m[t->size / 4 - 1] = 0x9ABCDEF0;
            ok = m[0] == 0x12345678 && m[t->size / 4 - 1] == 0x9ABCDEF0;
            backing[i] = b;   // marks target i as mapped; never dereferenced (the source is inaccessible while mapped)
        } else free(b);
        LOG("T1 %-12s %08lx+%06lx ALLOC %08lx MAP %08lx alias %s\n", t->name, t->addr, t->size, ra, rm, R_SUCCEEDED(rm) ? (ok ? "ok" : "BAD") : "-");
    }

    // T2: run code at 0x02000000 (mov r0, #42; bx lr) after making the page executable
    if ((optTests & 2) && backing[2]) {
        volatile u32 *b = (volatile u32 *)0x02000000;   // through the mirror: the heap source is inaccessible while mapped
        b[0] = 0xE3A0002A; b[1] = 0xE12FFF1E;
        Result rp = svcControlProcessMemory(g_proc, 0x02000000, 0, 0x1000, MEMOP_PROT, MEMPERM_READ | MEMPERM_WRITE | MEMPERM_EXECUTE);
        svcFlushProcessDataCache(g_proc, 0x02000000, 0x1000);
        __asm__ volatile("svc 0x94" ::: "r0", "r1", "r2", "r3", "r12", "memory", "cc");
        LOG("T2 prot rwx %08lx, calling\n", rp);
        recoverPc = 0;
        u32 v = callAt(0x02000000);
        LOG("T2 result %lu (42 expected)\n", v);
    }

    // T3: unaligned word load (ARMv5 rotates; ARMv6 with U=1 loads the unaligned word)
    if (optTests & 4) {
        static u8 buf[16] __attribute__((aligned(4))) = { 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88 };
        u32 v, p = (u32)buf + 1;
        __asm__ volatile("ldr %0, [%1]" : "=r"(v) : "r"(p));
        u32 sctlr = 0;
        LOG("T3 ldr at +1: %08lx (ARMv6 unaligned 55443322, ARMv5 rotated 11443322)\n", v);
        u16 h; p = (u32)buf + 1;
        __asm__ volatile("ldrh %0, [%1]" : "=r"(h) : "r"(p));
        LOG("T3 ldrh at +1: %04x (ARMv6 unaligned 3322, ARMv5 unpredictable)\n", h);
        (void)sctlr;
    }

    // T4: cost of a trapped write: the io page read-only, 2000 writes, each skipped by the handler
    if ((optTests & 8) && backing[6]) {
        Result rp = svcControlProcessMemory(g_proc, 0x04000000, 0, 0x1000, MEMOP_PROT, MEMPERM_READ);
        LOG("T4 prot r %08lx\n", rp);
        trapLo = 0x04000000; trapHi = 0x04001000; trapCount = 0;
        recoverPc = 0;
        volatile u32 *io = (volatile u32 *)0x04000000;
        io[0] = 1;   // one first, to see whether handlers work at all
        LOG("T4 first trap: count %lu other %lu type %lu far %08lx\n", trapCount, otherCount, lastType, lastFar);
        if (trapCount == 1) {
            u64 t0 = svcGetSystemTick();
            for (int i = 0; i < 2000; i++) io[i & 7] = i;
            u64 t1 = svcGetSystemTick();
            LOG("T4 2000 traps: count %lu, %.2f us each\n", trapCount, (double)(t1 - t0) / 2000.0 / (SYSCLOCK_ARM11 / 1e6));
            u64 t2 = svcGetSystemTick();
            for (int i = 0; i < 2000; i++) (void)io[i & 7];
            u64 t3 = svcGetSystemTick();
            LOG("T4 2000 plain reads of the page: %.3f us each\n", (double)(t3 - t2) / 2000.0 / (SYSCLOCK_ARM11 / 1e6));
        }
    }
    LOG("done\n");
    fclose(g_log);
    gfxExit();
    return 0;
}
