#!/usr/bin/env python3
"""Translate a DS game to C with Nds Game Studio's arm2c.py and compile the result for the 3DS with devkitARM.

  python3 tools/n2c_lift.py --ngs <nds-game-studio> --recipe <ngs>/native/games/<code>.json.gz --rom <rom> --out <dir>

--ngs is a checkout of the zerofrip/nds-game-studio fork on its "3ds" branch, which holds the 3DS changes to nitro-pc.

Stage 1 of the 3DS port (docs/RESEARCH.md section 5): does the translated C compile for the ARM11? Uses the recipe path of
native_build.py (no decompiled C), the "window" memory model of its macOS build (DS address = nds_mem + address, game
functions renamed with the ds_ prefix so they do not clash with newlib) and the runtime's own definitions (nitro-pc,
compiled here with devkitARM) to know which game functions the runtime replaces.

Everything written to --out is derived from the ROM: keep it local, never commit or send it.
The lifting logic follows native_build.py (Nds Game Studio, MIT license, native/RUNTIME-LICENSE.txt).
"""
import argparse
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DKA = Path("/opt/devkitpro/devkitARM/bin")
ARCH = ["-march=armv6k", "-mtune=mpcore", "-mfloat-abi=hard", "-mtp=soft", "-D__3DS__"]
RUNTIME_FLAGS = ARCH + ["-I/opt/devkitpro/libctru/include", "-std=gnu11", "-O2", "-Wall", "-Wno-unused", "-fno-builtin", "-fno-strict-aliasing"]
LIFT_FLAGS = ARCH + ["-std=gnu89", "-O1", "-w", "-fwrapv", "-fno-strict-aliasing", "-fno-builtin"]
OS_ONLY = {"os_win32.c", "os_posix.c", "audio_coreaudio.c"}  # the PC/Mac OS layers
OS_3DS = "os_3ds.c"  # the 3DS OS layer: compiled, but it replaces nothing of the game (its main is not the game's)
LINK_ONLY = {OS_3DS, "gx3d_pica.c"}  # 3DS-only runtime files (OS layer, GPU drawing): compiled with --link only
SHADER = "gx3d_pica.v.pica"  # the vertex shader of gx3d_pica.c, assembled by picasso into nds_pica_shader


def run(cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors="replace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ngs", required=True, help="nds-game-studio checkout")
    ap.add_argument("--recipe", required=True)
    ap.add_argument("--rom", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("-j", type=int, default=8)
    ap.add_argument("--link", action="store_true", help="also link a 3dsx (needs os_3ds.c on the fork's 3ds branch)")
    a = ap.parse_args()
    ngs = Path(a.ngs).resolve()
    sys.path.insert(0, str(ngs / "native" / "tools"))
    import arm2c
    import recipe
    import native_build as nb

    out = Path(a.out)
    (out / "obj").mkdir(parents=True, exist_ok=True)
    (out / "lift").mkdir(exist_ok=True)
    gcc = DKA / "arm-none-eabi-gcc"

    # 1. runtime (common files) with devkitARM: what it defines replaces the game
    # nitro-pc from the checkout: the 3DS changes are on the "3ds" branch of the zerofrip/nds-game-studio fork
    rt = ngs / "native" / "nitro-pc"
    branch = run(["git", "-C", ngs, "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    if branch != "3ds":
        print("note: nds-game-studio is on %r; the 3DS runtime changes are on the 3ds branch" % branch)
    if a.link and not (rt / OS_3DS).exists():
        sys.exit("--link needs %s (the 3ds branch of the zerofrip/nds-game-studio fork)" % OS_3DS)
    rt_srcs = sorted(p for p in rt.glob("*.c") if p.name not in OS_ONLY and (a.link or p.name not in LINK_ONLY))
    def cc_rt(src):
        obj = out / "obj" / ("rt_" + src.stem + ".o")
        p = run([gcc, *RUNTIME_FLAGS, "-I", rt, "-c", src, "-o", obj])
        return src.name, obj, p.returncode, p.stderr
    with ThreadPoolExecutor(a.j) as e:
        res = list(e.map(cc_rt, rt_srcs))
    for name, _, rc, err in res:
        if rc:
            print(err[:3000])
            sys.exit("runtime: %s does not compile" % name)
    rt_defs, rt_all = set(), set()
    for name, obj, _, _ in res:
        for line in run([DKA / "arm-none-eabi-nm", "--defined-only", "-g", obj]).stdout.splitlines():
            f = line.split()
            if len(f) == 3 and f[1] in "TDBR":
                rt_all.add(f[2])
                if name not in LINK_ONLY:
                    rt_defs.add(f[2])
    rt_objs = [obj for _, obj, _, _ in res]
    if a.link and (rt / SHADER).exists():
        rt_objs.append(shader_obj(gcc, rt / SHADER, out))
    print("runtime: %d files compiled, %d definitions" % (len(res), len(rt_defs)), flush=True)

    # 2. the game from the recipe and the ROM, with the per-game patches (as native_build.py)
    game = recipe.RecipeGame(a.recipe, a.rom)
    patches = nb.game_patches(game.code, True) if getattr(game, "twl", False) else nb.game_patches(game.code)
    if "stack_args" in patches:
        arm2c.set_stack_args(int(patches["stack_args"]))
    for addr, name in patches.get("names", {}).items():
        addr = int(addr, 16)
        game.functions[addr] = (name, *game.functions[addr][1:])
    game.data.update({name: int(addr, 16) for name, addr in patches.get("data", {}).items()})
    if not patches.get("overlays"):
        game.overlays = []
    multi = patches.get("overlays") == "multi"
    if multi:
        game.functions = {addr: game.functions[addr] for addr in game.main_addrs}
    for lo, hi in patches.get("shared_regs", []):
        lo, hi = int(lo, 16), int(hi, 16)
        for at in range(lo, hi, 4):
            raw = game.memory(at, 4)
            v = int.from_bytes(raw, "little") if raw and len(raw) == 4 else 0
            if lo <= v < hi and not v & 3 and v not in game.functions:
                game.functions[v] = ("func_%08x" % v, 0, False)
    for at, size in patches.get("entries", {}).items():
        at, size = int(at, 16), int(size, 16)
        for f, (name, fsize, thumb) in list(game.functions.items()):
            if f < at < f + fsize:
                game.functions[f] = (name, at - f, thumb)
        game.functions[at] = ("func_%08x" % at, size, False)
        game.main_addrs.add(at)
    for at, size in patches.get("merge", {}).items():
        at, size = int(at, 16), int(size, 16)
        for f in [f for f in game.functions if at < f < at + size]:
            del game.functions[f]
            game.main_addrs.discard(f)
        name, _, thumb = game.functions[at]
        game.functions[at] = (name, size, thumb)

    # 3. translate everything the runtime does not replace (no decompiled C on this path)
    by_addr = sorted(game.functions)
    names = {addr: game.functions[addr][0] for addr in by_addr}
    names = {addr: n if n in rt_defs else nb.HOST_PREFIX + n for addr, n in names.items()}
    to_lift = [f for f in by_addr if names[f] not in rt_defs]
    symbols = dict(names)
    code_ptr = {frm for frm, (kind, to) in game.relocs.items() if kind == "load" and (to & ~1) in symbols}
    lifter = arm2c.Lifter(game.memory, symbols, None, code_ptr)
    lifter.debug_pc = False
    lifter.hook_all = False  # mod hooks need per-architecture entry stubs (HOOK_ENTRY); not ported yet
    lifter.insn_hooks = {}
    lifter.sizes = {addr: game.functions[addr][1] for addr in by_addr}
    lifter.hooks = {int(k, 16): v for k, v in patches.get("hooks", {}).items()}
    lifter.exit_hooks = {int(k, 16): v for k, v in patches.get("exit_hooks", {}).items()}
    lifter.gates = {int(k, 16): v for k, v in patches.get("gates", {}).items() if ":" not in k}
    lifter.ov_gates = {}
    for key, fn in patches.get("gates", {}).items():
        if ":" in key:
            ov, addr = key.split(":")
            lifter.ov_gates.setdefault(int(ov[2:]), {})[int(addr, 16)] = fn
    if "eh_end_catch" in patches:
        lifter.eh_end_catch = int(patches["eh_end_catch"], 16)
    lifter.shared_ranges = [(int(lo, 16), int(hi, 16)) for lo, hi in patches.get("shared_regs", [])]
    lifter.arm_stack = bool(patches.get("arm_stack")) and lifter.eh_end_catch is None
    lifter.armcc_thumb = bool(patches.get("armcc_thumb"))
    lifter.mwcc_thumb_switch = bool(patches.get("mwcc_thumb_switch"))
    lifter.entry_first = bool(patches.get("entry_first"))
    lifter.msr_apsr = bool(patches.get("msr_apsr"))
    lifter.sub_modes = bool(patches.get("sub_modes"))
    lifter.jump_shift = bool(patches.get("jump_shift"))
    lifter.insn_exact = bool(patches.get("insn_exact"))
    lifter.bx_local = bool(patches.get("bx_local"))
    lifter.switch_more_bounds = bool(patches.get("switch_more_bounds"))
    t0 = time.time()
    plan = nb.overlay_plan(game) if multi else None
    if multi:
        bodies, done = nb.lift_multi(lifter, game, names, to_lift, plan)
    else:
        for _ in range(4):
            before = len(lifter.flag_funcs) + len(lifter.gosub_funcs)
            lifter.unhandled = []
            done = set()
            queue = [(f, names[f], game.functions[f][2]) for f in to_lift]
            bodies = []
            while queue:
                addr, name, thumb = queue.pop()
                if addr in done:
                    continue
                done.add(addr)
                bodies.append(lifter.lift(name, addr, thumb))
                for sub_addr, sub_name in list(lifter.new_subs.items()):
                    if sub_addr not in done:
                        queue.append((sub_addr, sub_name, lifter.sub_is_thumb(sub_addr, thumb)))
            if len(lifter.flag_funcs) + len(lifter.gosub_funcs) == before:
                break
    protos = {n for n in set(re.findall(r"CALL[FX]\((\w+)\)", "\n".join(bodies))) if not n.startswith("nds_")}
    head = ("#define NDS_EH 1\n" if lifter.eh_end_catch is not None else "") + arm2c.PRELUDE
    if lifter.arm_stack:
        head += arm2c.ARM_STACK_PRELUDE
    if lifter.shared_ranges:
        head += arm2c.xr_shared_macro(lifter.shared_ranges) + arm2c.XR_PRELUDE
    head += "\n".join("extern u64 %s();" % p for p in sorted(protos)) + "\n\n"
    tail = "\n" + lifter.hook_table() + (nb.ovsel_code(game, plan, set(patches.get("overlay_fallback", []))) if multi else "")
    print("game %s: %d functions translated in %.0f s, %d unhandled instructions, %d bytes of C"
          % (game.code, len(done), time.time() - t0, len(lifter.unhandled), sum(map(len, bodies))), flush=True)
    (out / "unhandled.txt").write_text("\n".join(lifter.unhandled))

    # 4. compile in parts (shared flag variables defined in part 0 only, as with "lift_parts")
    parts = max(1, a.j)
    size = sum(len(b) for b in bodies) // parts + 1
    chunks, cur, cur_len = [], [], 0
    for b in bodies:
        cur.append(b)
        cur_len += len(b)
        if cur_len >= size and len(chunks) < parts - 1:
            chunks.append(cur)
            cur, cur_len = [], 0
    chunks.append(cur)
    flags_def = "static u32 F_N, F_Z, F_C, F_V;"
    paths = []
    for k, chunk in enumerate(chunks):
        h = head.replace(flags_def, "u32 F_N, F_Z, F_C, F_V;" if k == 0 else "extern u32 F_N, F_Z, F_C, F_V;", 1)
        if k:
            h = h.replace("u32 nds_xr[14], nds_xr_in;", "extern u32 nds_xr[14], nds_xr_in;", 1)
        path = out / "lift" / ("lifted_%d.c" % k)
        path.write_text(h + "\n".join(chunk) + (tail if k == len(chunks) - 1 else "\n"))
        paths.append(path)
    t0 = time.time()
    def cc_lift(path):
        obj = out / "obj" / (path.stem + ".o")
        p = run([gcc, *LIFT_FLAGS, "-c", path, "-o", obj])
        return path.name, obj, p.returncode, p.stderr
    with ThreadPoolExecutor(a.j) as e:
        res = list(e.map(cc_lift, paths))
    bad = [r for r in res if r[2]]
    for name, _, _, err in bad:
        print("--- %s\n%s" % (name, err[:4000]))
    text = sum(int(line.split()[0]) for _, obj, rc, _ in res if not rc
               for line in run([DKA / "arm-none-eabi-size", obj]).stdout.splitlines()[1:])
    print("compile: %d/%d parts OK in %.0f s, .text of the translated code %d bytes" % (len(res) - len(bad), len(res), time.time() - t0, text))
    if bad:
        sys.exit(1)
    if a.link:
        link(a, nb, game, patches, names, lifter, plan, multi, rt_objs, rt_all, [obj for _, obj, _, _ in res], out)


def shader_obj(gcc, src, out):
    """The vertex shader assembled by picasso, as the words of nds_pica_shader (gx3d_pica.c)."""
    shbin = out / "obj" / "pica.shbin"
    p = run(["/opt/devkitpro/tools/bin/picasso", "-o", shbin, src])
    if p.returncode:
        sys.exit("picasso: " + p.stdout + p.stderr)
    data = shbin.read_bytes()
    data += bytes(-len(data) % 4)
    words = ", ".join("0x%08xu" % int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data), 4))
    c = out / "lift" / "pica_shader.c"
    c.write_text("unsigned int nds_pica_shader[] = {%s};\nconst unsigned int nds_pica_shader_size = %d;\n" % (words, len(data)))
    obj = out / "obj" / "pica_shader.o"
    p = run([gcc, *ARCH, "-c", c, "-o", obj])
    if p.returncode:
        sys.exit("pica_shader.c: " + p.stderr[:2000])
    return obj


def link(a, nb, game, patches, names, lifter, plan, multi, rt_objs, rt_all, lobjs, out):
    """Steps 4-6 of native_build.py for the 3DS: call tables, data addresses, link with libctru, 3dsx."""
    gcc = DKA / "arm-none-eabi-gcc"
    defined = set(rt_all)
    for obj in lobjs:
        for line in run([DKA / "arm-none-eabi-nm", "--defined-only", "-g", obj]).stdout.splitlines():
            f = line.split()
            if len(f) == 3:
                defined.add(f[2])
    ov_entries = list(plan[3].items()) if multi else []
    stubs = [(int(k, 16), v) for k, v in patches.get("stubs", {}).items()]
    table = sorted((addr, n) for addr, n in list(names.items()) + ov_entries + stubs + list(lifter.new_subs.items())
                   if n in defined or n in lifter.new_subs.values())
    gen = ["typedef unsigned int u32;"]
    gen += ["extern char %s[];" % n for _, n in table]
    gen.append("const struct { u32 arm; void *x86; } nds_fn_table[] = {")
    gen += ["  {0x%08x, %s}," % (addr, n) for addr, n in table]
    gen.append("}; const unsigned nds_fn_count = %d;" % len(table))
    gen.append("extern char %s[]; void *const nds_entry_fn = %s;" % (names[game.entry], names[game.entry]))
    gen.append("const u32 nds_build_info_offset = 0x%x;" % game.build_info)
    gen.append("const u32 nds_twl_info_offset = 0x%x;" % getattr(game, "twl_info", 0))
    gen.append("const int nds_has_c = 0;")
    gen += ["const u32 %s = %s;" % (name, patches.get("values", {}).get(name, "0")) for name in nb.PATCH_VALUES]
    open_screen = patches.get("functions", {}).get("nds_open_screen")
    if open_screen:
        gen.append("extern char %s%s[]; void *const nds_open_screen = %s%s;" % (nb.HOST_PREFIX, open_screen, nb.HOST_PREFIX, open_screen))
    else:
        gen.append("void *const nds_open_screen = 0;")
    rt_names = sorted(n for n in rt_all - {"main"} if re.fullmatch(r"[A-Za-z_]\w*", n))
    gen += ["extern char %s[];" % n for n in rt_names]
    gen.append("const struct { const char *name; void *p; } nds_runtime_syms[] = {")
    gen += ['  {"%s", %s},' % (n, n) for n in rt_names]
    gen.append("}; const unsigned nds_runtime_sym_count = %d;" % len(rt_names))
    gen.append('const char nds_runtime_version[] = "3ds";')
    data = [(n, addr) for n, addr in sorted(game.data.items()) if n not in rt_all and re.fullmatch(r"[A-Za-z_]\w*", n)]
    gen += ["const unsigned nds_addr_%s = 0x%08xu;" % (n, addr) for n, addr in data]
    gen.append('const char nds2cia_game[] = "%s"; /* os_3ds.c: sdmc:/nds2cia/args_<code>.txt */' % game.code)
    gen_path = out / "lift" / "tables.c"
    gen_path.write_text("\n".join(gen) + "\n")
    gobj = out / "obj" / "tables.o"
    p = run([gcc, *ARCH, "-c", "-w", "-std=gnu89", gen_path, "-o", gobj])
    if p.returncode:
        sys.exit("tables.c: " + p.stderr[:3000])
    elf = out / (game.code + ".elf")
    libs = ["-L/opt/devkitpro/libctru/lib", "-lcitro3d", "-lctru", "-lm"]
    def ld(extra):
        rsp = out / "link.rsp"
        rsp.write_text("\n".join('"%s"' % o for o in rt_objs + lobjs + [gobj] + extra))
        return run([gcc, "-specs=3dsx.specs", *ARCH, "-Wl,-Map," + str(out / (game.code + ".map")), "@" + str(rsp), *libs, "-o", elf])
    p = ld([])
    missing = sorted(set(re.findall(r"undefined reference to `([^']+)'", p.stderr)))
    if missing:
        stub = out / "lift" / "missing.c"
        lines = ["void nds_missing(const char *);"]
        lines += ['unsigned long long %s(void) { nds_missing("%s"); return 0; }' % (m, m) for m in missing]
        stub.write_text("\n".join(lines) + "\n")
        sobj = out / "obj" / "missing.o"
        run([gcc, *ARCH, "-w", "-std=gnu89", "-O1", "-fno-builtin", "-c", stub, "-o", sobj])
        print("symbols without a definition (stubs): %d %s" % (len(missing), " ".join(missing[:40])))
        p = ld([sobj])
    if p.returncode:
        sys.exit("link: " + p.stderr[:5000])
    tool = Path("/opt/devkitpro/tools/bin/3dsxtool")
    x = out / (game.code + ".3dsx")
    p = run([tool, elf, x])
    if p.returncode:
        sys.exit("3dsxtool: " + p.stdout + p.stderr)
    print("linked: %s" % x)
    for line in run([DKA / "arm-none-eabi-size", elf]).stdout.splitlines():
        print("  " + line)


if __name__ == "__main__":
    main()
