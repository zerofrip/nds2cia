# Running DS games natively on the 3DS by static compilation: research report (2nd edition, 2026-12-21)

## 1. Conclusions

- **For speed, a native port beats emulation by a wide margin.** Existing ports report 60 fps on the New 3DS
  (Pokémon Black 2/White 2) and full speed even on the old 3DS (HeartGold/SoulSilver, Platinum). NooDS-3DS reaches only
  30–65% of real time in many 3D games, Solatorobo included.
- **The approaches need very different things.**
  - (A) For a game with a decompilation (the game turned back into C), compile the C for the 3DS and implement the DS
    hardware in software below the SDK. Every existing port uses this approach.
  - (B) A generic tool that translates machine code without a decompilation but keeps hardware emulation has large
    performance and correctness problems (section 2).
  - (E) There is an existing generic implementation that translates the ARM machine code to C and runs it on a PC
    implementation of NitroSDK: Nds Game Studio's `arm2c.py` + `nitro-pc` (MIT). On the PC it has recipes for 113 titles,
    and Black 2, HeartGold, SM64DS and others start and display (section 6). It is the first candidate for the generic
    part on the 3DS. It has not been built or run on a 3DS yet.
- **On the console, a 3DS app can place memory at DS addresses (section 4).** Heap memory could be mirrored to
  0x02000000 and 0x04000000, and code at 0x02000000 ran. Catching I/O writes with an exception costs 5.4 µs per write, so
  I/O must be called directly from the translated code or the SDK implementation, not trapped.
- **Solatorobo: method E first, method A as the fallback.** All 19 code modules of the local ROM match the decompilation
  (section 3.1), so its dsd configuration can produce a method E recipe. Method A is feasible as a fallback: 98.4% of the
  code is matched (8,235 of 8,287 functions) and drafts exist for the rest, and after one type fix 1,798 of 1,903 files
  (94.5%) pass a devkitARM GCC syntax check (section 3).
- **The generic part (DS hardware/SDK layer) is reusable across games.** Games built on NitroSDK/TwlSDK/NitroSystem use
  the same API. The planned base for nds2cia's generic part is `nitro-pc` (MIT). The compatibility layer of the
  Black 2/White 2 port (`port/nitro`, GPL-3.0) serves as a reference for what `nitro-pc` lacks (for example parts of 3D).

## 2. Comparison of approaches

| Approach | What it does | Generality | Speed | Main problems |
|---|---|---|---|---|
| A. Decompilation + compatibility layer | Compile the game's C and the SDK's C with GCC for the ARM11. Implement the DS hardware (memory, I/O registers, DMA, interrupts, 2D/3D, sound, card) in software below the SDK | Layer is generic; each game needs a decompilation | Best (native; 60 fps examples exist) | Decompilation completeness. MWCC-specific syntax. Struct layout. Hand-written SDK assembly |
| B. Static recompilation | Translate the ARM machine code to C (or ARM11 code) and keep the emulator's hardware implementation (the ndsrecomp approach) | High | Emulator +10–35% (estimate) | Hardware emulation such as 2D/3D remains (about half of NooDS's time). Code not found statically (31% of ARM7 for SM64DS in ndsrecomp) needs an interpreter/JIT |
| C. Run the original machine code directly | Run the ARMv5 code unchanged on the ARM11 with memory at the DS addresses, trapping only I/O | High | High for the CPU part (unmeasured) | Mirrors at 0x02000000 and 0x04000000 and execution at 0x02000000 are confirmed; other regions (0x00000000/ITCM and others) are unverified. I/O traps cost 5.37 µs per write (measured). SWI (BIOS calls) and CP15 instructions must be rewritten. Unaligned loads behave differently |
| E. Machine code → C + SDK implementation (Nds Game Studio) | Translate the ARM machine code to C from function positions (a recipe) and replace the SDK functions with a PC implementation (`nitro-pc`). No game C needed | High (given a recipe) | Unmeasured on the 3DS (expected high: no interpreter) | Making recipes (from dsd's `symbols.txt`). Porting `nitro-pc` to the 3DS (graphics, sound, OS layer). Unimplemented 2D/3D features |
| D. Improve the emulator | NooDS-3DS JIT redesign and similar | All games | +5–10% (estimate in JIT_M2_DESIGN §8) | Non-CPU work such as rendering is about half of the time |

Existing ports (local `ds-decomp/3ds-port`):

| Port | Source | Approach | Reported speed |
|---|---|---|---|
| Black-And-White-2-3DS | pret-style decompilation (complete) | A. Compatibility layer `port/nitro`, about 97k lines; 3D through the PICA200 | 60 fps on New 3DS (30 Hz field interpolated) |
| pokeplatinum-3ds / 3ds-platinum | pret/pokeplatinum | A | For New 3DS |
| kohjoh / sinjoh | HGSS / Platinum decompilations | A (lightweight runtime) | Full speed on old 3DS |
| sm64ds-3ds / super-mario-64-3ds | sm64ds-decomp | A | In development / stable |
| ndsrecomp | Any ROM | B (x64, together with the Dynarmic JIT) | PC only, not 3DS |

## 3. Solatorobo

### 3.1 ROM (output of `tools/ndsinfo.py`, local USA dump)

- Game code VCDE, DSi-enhanced (unit code 2), 64 MB image (0x3c7d800 bytes used), 1,902 files.
- ARM9: 0x5527c bytes at 0x02004000 (compressed). 16 overlays (0x196480 bytes in RAM in total, all compressed) with three
  load addresses (0x0214b1a0, 0x021ccda0, 0x021fa6a0).
- ARM7: 0x2909c bytes at 0x02380000, no ARM7 overlays.
- DSi arm9i: 0x2afa0 bytes at 0x02400000.

The SHA-1 of the whole ROM does not match the decompilation's `solatorobo_usa.sha1`, not even when cut to the used size.
The ROM was therefore extracted with dsd 0.12.1 (built with the patches that come with the decompilation), and the module
hashes of the configuration made by `dsd init` were compared with the decompilation's `config/usa/arm9/config.yaml`.
**All 19 modules (ARM9 main, ITCM, DTCM, 16 overlays) match.** The whole-file difference lies outside the modules, and the
ROM can be used with the decompilation as it is.

### 3.2 Decompilation (`ds-decomp/solatorobo-decomp`)

- Compiler MWCC dsi/1.3, language C++ (some C). About 1,630 game source files and 271 library files (NitroSDK
  os/gx/fx/fs/card/mi/snd/wm and others, NitroSystem g3d/g2d/snd/gfd/fnd, MSL, runtime, Mobiclip).
- 98.4% matched. The 52 unmatched items have `#ifdef NONMATCHING` drafts; 20 of them are recorded as "fakematch".
- The ARM7 binary is not decompiled (it is the SDK's ARM7 component). As in the BW2 port, the layer must implement the ARM7
  services (sound sequencer, card, RTC, touch, wireless).
- Some ROM data (string pools and similar) is extracted from the ROM at build time as `romdata/*.inc` (needs dsd).

### 3.3 Does it compile with GCC? (`tools/gcc_survey.sh`)

All 1,903 files were checked with devkitARM GCC (`-march=armv6k`, `-fsyntax-only`).

| Condition | Pass | Error |
|---|---|---|
| As is | 861 | 1,042 |
| `u64`/`s64` aligned to 4 bytes | 1,798 (94.5%) | 105 |

- The first 940 errors are all the static struct-size check (`SIZE_ASSERT`). MWCC aligns 64-bit integers to 4 bytes,
  GCC's EABI to 8 bytes. `__attribute__((aligned(4)))` on the `typedef` fixes them. This keeps the struct layout identical
  to the DS, which also suits code that reads ROM data directly as structs.
- The remaining 105 errors:
  - Libraries, 62: mostly MWCC `asm void f() { ... }` hand-written assembly (OS context switch, matrix math, memory copy,
    SHA-1, the Mobiclip video decoder). A port replaces them with C or with the layer's implementation.
  - Game, 24: MWCC inline assembly (`asm` blocks), macros containing `#`, a `volatile` reference, small C++ rule
    violations, copy protection (ov004, DSProt). A port stubs ov004.
  - Includes of ROM-derived data, 19 (need extraction with dsd).
- This is a syntax check only; linking and running have not been tried. Apart from the layer, the game side is expected to
  need a few dozen fixes.

### 3.4 Effort estimate (approach A)

| Work | Content | Estimate |
|---|---|---|
| Build system | Extraction with dsd, GCC build, overlay linking (as in BW2) | Medium |
| Compatibility layer | Reuse BW2's `port/nitro` (memory, I/O, DMA, interrupts, threads, FS, ARM7 services) | Medium (if reusable) |
| 3D | Draw NitroSystem G3d's GX commands with the PICA200 (BW2's `port_gx3d_pica.c`) | Large (Solatorobo is mostly 3D) |
| Video | C implementation of Mobiclip (movies) | Medium |
| Game-specific fixes | The 24 files above, C++ differences, layout-dependent code | Medium |
| DSi enhancements | Run in DS mode (`OS_IsRunOnTwl()` FALSE, as in BW2) | Small |

## 4. Console check of DS-address placement

Approach C (run the original machine code directly) and approach E (run translated code at the DS addresses) both need a
3DS app to place memory at the DS addresses (main RAM at 0x02000000, I/O at 0x04000000 and so on). `experiments/memprobe`
checked this on a New 3DS (Luma3DS, 3dsx started through the netloader), one item per run (`target=`/`tests=` in
`options.txt`).

| Item | Result |
|---|---|
| Unaligned word load (`ldr` at address +1) | `55443322`: ARMv6 behavior (no rotation), unlike the DS's ARMv5 (`11443322`). `ldrh` also behaves as on ARMv6 |
| `svcControlMemory` ALLOC at a DS address | Not tested (left out of later runs; mirrors are sufficient, so it is not required) |
| Heap mirrored to 0x02000000 (4 MB) with `svcControlProcessMemory` MAP | Succeeds; reads and writes through the mirror are correct |
| The same at 0x04000000 (8 KB, I/O) | Succeeds |
| Run code at 0x02000000 (made RWX with MEMOP_PROT, caches cleaned, then called) | Succeeds (`mov r0,#42; bx lr` returned 42) |
| 0x04000000 made read-only, writes caught by an exception handler (2,000 writes) | **5.37 µs** per write (about 1,400 ARM11 cycles); a plain read costs 0.034 µs |

Findings:

- **After MAP, the source heap is no longer accessible.** Reading it raises a data abort (page permission fault). This is
  what stopped the console in the 0x02000000 probe: Luma's crash dump shows FAR at the source address 0x0800D000 and a page
  permission fault. The first run (all items at once) goes through the same check, so the same cause is assumed there.
  Later runs use only the mirror address.
- **Memory and code can be placed at DS addresses.** Approach E's "DS address = 3DS address" layout (as in `nitro-pc`'s
  Win32 build) looks achievable on the 3DS too. Other regions such as around 0x00000000 (ITCM) are unverified.
- **Implementing I/O with traps is far too slow.** Games touch registers hundreds to thousands of times per frame; at
  5.4 µs each this eats the frame time. I/O must be called as functions from the translated code or handled by replacing
  SDK functions.
- The unaligned-load difference can be absorbed at translation time by replacing those instructions with rotating loads.
  Approach C, which runs the original machine code, would have to find and rewrite every such instruction.
- Other known problems of approach C:
  - The DS's `swi` (BIOS call) is a Horizon system call on the 3DS, so every occurrence must be rewritten.
  - CP15 instructions (cache/TCM setup) cannot run in user mode.

## 5. Recommendations and next steps

1. **Use approach E (Nds Game Studio's `arm2c.py` + `nitro-pc`) as the base of the generic part and try a 3DS port.**
   1. Check whether the C produced by `arm2c.py` compiles with devkitARM. The output assumes 32-bit x86; list those
      assumptions.
   2. Port the OS layer of `nitro-pc` (`os_posix.c` is the closest), graphics (gfx/gx3d) and sound (snd) to the 3DS. Place
      memory with the mirrors from section 4.
   3. Start with titles that have recipes and whose ROMs are available locally: Black 2 (`IREO`), HeartGold (`IPKE`),
      SM64DS (`ASMP`).
2. **For Solatorobo, make an approach E recipe from the dsd configuration (`symbols.txt`).** The modules are confirmed to
   match (3.1). Approach A (compile the decompiled C with GCC) is the means to replace parts that do not work with approach
   E, or to gain speed if needed.
3. Use the compatibility layer of approach A (BW2's `port/nitro`) as a reference for what `nitro-pc` lacks (for example the
   unimplemented 3D features).
4. Licensing: the decompilation is CC0, `nitro-pc`/`arm2c.py` are MIT, the BW2 port is GPL-3.0. nds2cia becomes GPL-3.0
   only if BW2 code is reused.
5. Handling: ROMs, extracted data and code or binaries generated from a ROM (translated C, modules) are never committed or
   sent anywhere.

## 6. Nds Game Studio (`ds-decomp/nds-game-studio`)

- A PC launcher (Rust/Bevy) plus the translator and runtime in `native/` (MIT). It builds a native module from the user's
  ROM on the spot; nothing containing game code is distributed.
- Flow: load the ROM at the DS addresses → translate `symbols.txt` and the ARM machine code to C with `tools/arm2c.py`
  (about 1,000 lines) → compile with `gcc -m32` (Windows) or clang (Mac) → link with `nitro-pc` (registers, BIOS, threads,
  2D, 3D, sound, saves; about 7,300 lines of C).
- Memory layout: on Windows, DS address = host address. On the Mac a 4 GB window is reserved and addressed as
  `nds_mem + a`.
- Status (`native/GAMES.md`, automatic check on Windows): recipes for 113 titles. Black 2 (IREO), HeartGold (IPKE), SM64DS
  (ASMP) and others start and display. Most are "experimental": some crash or show nothing.
- Known limits: games without named SDK functions do not run. 3D shadows, fog, edge marking and toon tables, 2D mosaic and
  capture, and per-line effects are not implemented. Thread switching is cooperative.
- There is no recipe for Solatorobo or DQ9.

## 7. 3DS port, stage 1: does the translated code compile for the ARM11? (2026-12-21)

`tools/n2c_lift.py` runs the recipe path of Nds Game Studio's `native_build.py` (no decompiled C) and compiles the result
with devkitARM (`-march=armv6k -mtune=mpcore -mfloat-abi=hard`, `-O1` as on the PC). Memory uses the "window" model of the
macOS build (DS address = `nds_mem` + address; `arm2c.py` selects it on any host other than 32-bit Windows). With the
mirrors of section 4, `nds_mem` might be 0 at run time; this is not tested, and only the 0x02000000 and 0x04000000 mirrors
are verified. Game
functions get the `ds_` prefix so they do not clash with newlib. Mod hooks are off (their entry stubs are per architecture).

Runtime (`nitro-pc`, common files): 12 of 13 files compile unchanged with devkitARM. `context.c` (green threads: saving and
loading host registers in assembly) has variants for i386, x86_64 and arm64 only; it needs an ARM32 variant. Until then the
tool reads the names `context.c` defines (`OS_SaveContext`, `OS_LoadContext` and others) from its source, so the game's own
versions are replaced by the runtime's as in `native_build.py` and are not translated. The OS layer
(`os_win32.c`/`os_posix.c`) needs a 3DS version (`os.h`, about 130 lines of interface).

Pokémon Black 2 (`IREO`, local ROM):

| Step | Result |
|---|---|
| Translation | 41,453 functions in 101 s, 31 unhandled instructions, 69 MB of C |
| Compilation (8 parts, 8 jobs) | 7 of 8 parts compile in 79 s; their `.text` is 22.7 MB |
| The failing part | One function of overlay 337 decodes as `ldmdb pc!, {...}` (write-back to `pc`, probably data decoded as code). The translator writes the new base back to the constant `pc` value (`0x2181044u = ...`), which is not valid C. The error is in the generated C, not specific to the 3DS; why the Windows build does not hit it has not been checked |

Notes:

- Code size: about 26 MB of `.text` for the whole game at `-O1` is an estimate extrapolated from the 7 compiled parts
  (22.7 MB measured). It is expected to fit in the New 3DS application memory, but nothing is linked or loaded yet.
  A 3DS executable loads at 0x00100000, so 26 MB of code plus runtime data ends close to the DS addresses
  0x01FF8000 (ITCM) and 0x02000000 (main RAM): whether the program and the DS mirrors can share the address space is
  unverified. Load time and instruction-cache pressure are open questions.
- Next steps: work around or fix the `ldm` case, write the ARM32 `context.c` variant (it provides the runtime's
  `OS_SaveContext`/`OS_LoadContext` that replace the game's) and a 3DS OS layer, link, and start the game on the console.

## 8. 3DS port, stage 2: ARM32 runtime, first target, memory budget (2026-12-21)

**ARM32 context switch.** A 32-bit ARM variant of `nitro-pc`'s `context.c` (AAPCS with VFP: r4-r11, d8-d15, sp and lr
saved in the thread's slot; same structure as the arm64 variant). The 3DS changes to the runtime are kept on the `3ds`
branch of the owner's fork of Nds Game Studio (`zerofrip/nds-game-studio`); `tools/n2c_lift.py` compiles the runtime
from that checkout. With this change, all 13 common runtime files compile with devkitARM, and the game's
`OS_SaveContext`/`OS_LoadContext` are replaced by the runtime's again. The ARM32 code ran on the console in stage 3
(section 9).

**First target: Super Mario 64 DS (`ASMP`) instead of Black 2.** The runtime loads the whole ROM into memory
(`os_file_load`). The Black 2 ROM is 512 MB, more than the 3DS has; it needs reads from the file on demand first. SM64DS
is 16 MB and not DSi-enhanced:

| Step | Result |
|---|---|
| Translation | 11,383 functions in 16 s, 1 unhandled instruction, 20 MB of C |
| Compilation (8 parts) | all 8 compile in 22 s; `.text` of the translated code 8.1 MB |

**Memory budget (measured from the compiled runtime objects).** The runtime is sized for a PC. Its static data alone
(`.bss`) is about 51 MB: `gx3d.c` 30.7 MB (polygon lists for 8,192 polygons × 5), `gfx.c` 11.5 MB, `calltab.c` 8.5 MB,
`present.c` 1 MB. At run time it also allocates a 40 MB texture arena (`gx3d.c`), four frame buffers of 2688 × 1152
pixels (49 MB, `present.c`), 32 MB for the DS main memory area, 10 MB of VRAM, 32 MB for the empty GBA slot and a 16 MB
main stack. A 3DS executable and its `.bss` are loaded from 0x00100000, so code plus `.bss` must end below 0x01FF0000
(the start of the area the runtime reserves for the DS ITCM at 0x01FF8000) for the DS addresses to stay free, and the GBA slot area 0x08000000 is where the 3DS heap starts. A 3DS
profile of the runtime is therefore needed: frame size 256 × 192, smaller polygon lists and texture arena, no GBA slot,
smaller stacks. These sizes are a plan; none of them is measured on the console yet.

**Next steps:** the 3DS profile above (on the fork's `3ds` branch), a 3DS OS layer (`os.h`: memory with the
mirrors of section 4, files on the SD card, threads, events, time, sound through the DSP). The runtime talks to the PC
launcher through shared memory (frames) and standard input (keys); the 3DS OS layer can play the launcher's part (copy
the frames to the 3DS screens, send the 3DS buttons as input packets), so the runtime itself needs few changes. Then link,
make a 3dsx and start SM64DS on the console.

## 9. 3DS port, stage 3: Super Mario 64 DS runs on a New 3DS (2026-12-21)

The runtime's 3DS changes are on the `3ds` branch of the owner's fork of Nds Game Studio: the ARM32 context switch, a
3DS OS layer (`os_3ds.c`) and a 3DS memory profile (`#ifdef __3DS__`). `tools/n2c_lift.py --link` builds a 3dsx (call
tables, data addresses, libctru). The 3dsx is sent with the netloader; the ROM is read from the SD card.

**OS layer.** DS memory is mirrored at the DS addresses with `svcControlProcessMemory` (section 4), so `nds_mem` is 0.
On the PC the runtime writes its frames to shared memory for the launcher and reads key packets on standard input; on
the 3DS a thread of `os_3ds.c` plays the launcher (it copies the frames to the two screens at each VBlank and sends the
buttons and the touch screen as input packets). Sound goes through the DSP. The libctru linear heap is limited to 8 MB so
that the regular heap gets the rest (94 MB of 124 MB application memory).

**Memory profile.** 256 × 192 frames, 2048 polygons, an 8 MB texture arena, no GBA slot, a 4 MB main stack, and the
8 MB call table on the heap. Code plus `.bss` of SM64DS end at 0x0191B0C0, below the DS addresses.

**Result (New 3DS, SM64DS, measured).**

| Item | Result |
|---|---|
| Start | the game starts, shows its touch screen, and after a touch shows the title screen (logo and copyright line) on the top screen |
| Run | 3,600 frames, then a clean exit back to the Homebrew Launcher |
| Game speed | the game swaps 3D frames about 47 times per second (2,833 swaps in 60 s) |
| Frames shown | about 6 per second; 7.5 per second after spreading the helper threads over cores 0-2 (render thread alone on core 2) |

The game swaps 3D frames at about 47 per second while only 6 to 7.5 frames per second are shown, which points at
drawing as the bottleneck: `nitro-pc` draws 2D and 3D in software on its render thread. How close the game logic itself
is to real time has not been measured separately. Section 10 measures the drawing stages and moves the 3D to the GPU.

Problems found and fixed on the console: the call table did not fit in the default heap; exit crashed in
`hidScanInput` because libctru closed HID while the launcher thread still ran; the single-buffered screens were never
presented (`gfxSwapBuffers`); ending the process with `svcExitProcess` left the Homebrew Launcher's netloader unusable,
so exit goes through libctru's `exit()`. The DSP firmware file had been moved out of `/3ds/` on the SD card; a copy was
put back.

## 10. 3DS port, stage 4: where the drawing time goes, 3D on the GPU, 29 frames per second (2026-12-21)

**Measurement.** `--profile N` (fork, `gfx.c`) logs the average time of each drawing stage. On the SM64DS title screen
the render thread spent, per drawn frame: 3D 33 ms, 2D of the top screen 41 ms, 2D of the bottom screen 47 ms. The 2D
lines, drawn by one thread, were the larger part (36 and 42 ms), not the 3D.

**Changes (fork, branch `3ds`).**
- 2D lines are drawn in bands over the helper threads, like the 3D and the composition already were.
- The mixing loop walks the shown backgrounds sorted once per line by priority, instead of trying four priorities ×
  four backgrounds per pixel; text backgrounds are read a tile (8 pixels) at a time. These run on every platform. A
  differential test (old versus new `render_engine` on 300 random snapshots, both engines) gives identical pixels, and
  three deliberate mutants are detected.
- 3D on the PICA200 through citro3d (`gx3d_pica.c`, 3DS only): the clipped polygons of `gx3d.c` become GPU triangles
  in a 256 × 192 target. Toon and highlight are applied per vertex; modulate and decal use the texture combiner; the
  picture is read back for the existing 2D composition. The GPU draws while the CPU draws the top screen's 2D lines.
  `--gpu 0` keeps the software path; `--gpu-check N` draws both and logs the difference.
- `n2c_lift.py --link` assembles the vertex shader with `picasso` and links `citro3d`.

**Result (New 3DS, SM64DS title, measured).**

| Stage | Before | After |
|---|---|---|
| 3D (render thread) | 33 ms | 2.6 ms (GPU drawing overlaps the 2D) |
| 2D lines, top / bottom screen | 36 / 42 ms | about 10 / 10 ms |
| Frames shown per second | 7.5 | 20 |

`--gpu-check`: the GPU picture differs from the software one by about 1 per colour channel on average. The background
colour is 8 on the GPU and 7 in software, which truncates it. Not drawn by the GPU yet: edge marking, wireframe
polygons and shadow polygons (the software path does not draw shadows either). A translucent polygon over a clear colour
of alpha 0 blends with that colour on the GPU, but not in software.

A drawn frame then took about 31 ms of render-thread time, yet frames were shown every third VBlank (20 per second),
not every second one (33.4 ms). Measured next (`--profile`):

- The game itself runs at 59 frames per second; its pace was not the cause.
- At each drawn frame the game thread first copies a snapshot of the 2D state (about 1 MB, VRAM included): 9 ms. The
  drawing starts after the copy, so copy plus drawing exceeded two VBlanks.
- The helper thread on core 1 (time-limited by the system, shared with sound) needed about 7.5 ms more than the render
  thread for an equal half of the 2D work.

Changes: the snapshot copies only the 16 KB VRAM pages a bank occupies (identical result: a differential test over
400 random bank layouts, two mutants detected), and the threads take lines and rows by pieces of 8 as they come.

| Stage | Before | After |
|---|---|---|
| Snapshot (game thread) | 9 ms | 1.4 ms |
| Drawing (render thread) | about 31 ms | about 30 ms |
| Frames shown per second | 20 | 29 (every second VBlank) |

For 60 frames per second a frame would have to be drawn in under 16.7 ms; the 2D lines (about 9 ms per screen) and the
composition (about 3 to 5 ms per screen) are the largest parts left. Moving the 2D to the GPU is the next candidate.
This is a plan, not measured.

## 11. 3DS port, stage 5: past the title screen? Two bugs found, the menu not reached yet (2026-12-21)

Goal: play Super Mario 64 DS beyond the title screen on the New 3DS. Two runtime bugs were found and fixed
(Nds Game Studio fork, `3ds` branch); the main menu has not been reached yet.

**The game stopped at the title screen (sound).** A watchdog added to the launcher thread logs, when the game's frame
counter stops for 3 seconds, where the game thread is. It was in game code, with no OS call and the GPU idle. The loop
was the sound library waiting for the reply to a command list. The game sends its sound commands to the ARM7 in lists
(at most 8 waiting); the runtime processes each list and counts it in the game's shared sound work, which the game
polls. The game's first command (number 25, the address of the shared work) was mapped to the wrong runtime command, so
the runtime never learned that address and never answered; at the stop 8 lists were waiting and none had been
answered. Three commands in the log (`--snd-log`) give the numbering from 21 up: 21 with the arguments of
OUTPUT_SELECTOR, 22 with those of LOCK_CHANNEL, 25 with the shared work's address, each 4 below today's numbers. The +3
for numbers 3 to 20 is the mapping that already existed for older games. A new patch value `nds_snd_launch_ids` (this
game only) adds the +4 from 21 up. After the fix: no warning, no watchdog line, runs of about 2 to 3 minutes without a
stop.

**The console's keys did not reach the game.** Keys and stylus go from the launcher thread through a queue to the
runtime's input thread, which ran on core 0 at the game thread's priority. With keys injected live, the key register
read by the game never changed; with the runtime's own `--keys` script (run on the game thread) it did. The assumed
cause, not measured: the 3DS kernel does not share a core between threads of equal priority, so the input thread did
not run while the game thread was busy. The input thread now runs one priority level above the game (it only waits for
packets). After that, live touches changed screens and a live START was logged at the key register.

**Where it is now.** The European version opens with a black "TOUCH TO START" screen, then a title with the logo on
the top screen; a touch there shows a white screen with Mario's face on the bottom screen. START is read by the game
(logged at the key register) but changes nothing there; A and a touch start sound sequences. The way from that
screen to the file select is not known yet.

Also fixed: the exit key combination hung the console twice. With the game thread lowered to the lowest priority
before the exit (and the GPU work ended before the display is closed), the console returned to the Homebrew Launcher.
The PC build likely had the same sound stop; it had only been run without input. Not checked.

## 12. 3DS port, stage 6: Super Mario 64 DS reaches gameplay (2026-12-21)

The game now goes from the title to gameplay with Yoshi under control on the New 3DS, in runs of 3 to 4 minutes. The way
through the menus, found by comparing captures with an emulator (NooDS) run of the same steps: touch the "TOUCH TO
START" screen, then ADVENTURE at the bottom of the title screen, then a file. Two more runtime bugs were fixed (Nds Game
Studio fork, `3ds` branch).

**Labels upside down (GPU textures).** The bottom-screen buttons of the title and the file select are 3D polygons. On
the GPU they showed the wrong label, upside down; software 3D drew them right. A dump of both pictures of the same frame
matched in shape and position and differed only in the texture's vertical direction: the GPU takes the bottom row of a
texture as t = 0, and the rows were uploaded top first. They are now uploaded bottom first; both pictures then matched.

**Stop after starting a new game (nested interrupts).** The watchdog and samples of the game thread's call stack (from
a temporary build with `-finstrument-functions`) showed one function (0x0205a358) at the top of the stack in every
sample for 5 s. It reads a flag once and spins on the register while it is nonzero; the flag is cleared when a DMA
transfer (DMA3) completes. At that point the runtime was inside an interrupt handler (`in_irq` = 1) with interrupts
re-enabled by the game (cpsr 0x1f), and IF showed 0x240800 pending (DMA3, IPC, GX FIFO). The runtime never delivers an
interrupt while a handler runs, so the flag stayed set. Delivering the pending interrupts at a hook on that function's
entry, 8 times, still left the flag at 1 (the DMA3 bit came back after each delivery); delivering them until the flag
was 0 cleared it. This is now the value `nds_irq_nest` (the flag's address, this game only) with that hook: one source
per call of the handler, until the flag is 0, at most 4096 times.

After both fixes the console showed the sky, the flyover, Mario leaving the pipe, the scene with Mario, Luigi and Wario,
then Yoshi, who walked, turned and jumped (the map turned with him). No stop was logged in runs of 3 to 4 minutes.
Peach's letter, which the emulator shows first, was not captured on the console. Not checked.

## 13. 3DS port, stage 7: the GPU composes the screens, about 30 frames shown per second (2026-12-22)

Before this stage the render thread drew both 2D engines on the CPU, read the GPU's 3D picture back, mixed everything
per pixel and copied the result to the screens. In gameplay (Yoshi in front of the castle, `--profile`) that took
3D 4 to 7 ms, engine A 12 to 19 ms and engine B 11 to 17 ms a frame; the game itself ran at 59 to 60 frames per second
but only 95 to 104 frames were shown in 5 s. A timing split of the line work (both engines, one thread) gave
backgrounds 4.0 ms, objects 4.2 ms, windows 0.2 ms and the per-pixel mix 12.1 ms: the mix was the largest part.

**The GPU composes.** Each finished 2D line now goes into a 256x256 texture in the GPU's tiled layout, with the
mix's alpha meaning kept (255 solid, 0 "show 3D here", eva*16 blended over 3D). The GPU draws each screen in four
passes: the 2D pixels with alpha 0, the 3D picture (the 3D target's colour buffer used as a texture, no read-back),
the 2D pixels with alpha above 0 blended over it, then the master brightness as a constant colour. The result goes
straight to the display framebuffers; the CPU copy is gone. A data-cache flush by `svcFlushProcessDataCache` took
0.5 ms where the GSP service call took about 2.5 ms.

**Painting instead of searching.** On lines without windows, without second blend targets and with no brightness
effect, the layers are drawn back to front instead of searching the top two layers for each pixel. A check on the
console compared the two methods on 852 464 lines: no pixel differed. In gameplay 99.98 % of lines qualify.

Both are the per-game value `nds_gpu_compose` (this game only; other games and the PC builds unchanged).

Result: 3D about 4 ms, lines of engine A about 7 ms and of engine B about 10 ms, GPU step about 1.6 ms. Frames shown
in 5 s: 146 to 166 (132 to 190 in the final build), about 30 per second. Title, file select, Peach's letter (seen on
the console for the first time), gameplay and the turning map matched the emulator (NooDS). The file select's bottom
screen is bluish on the GPU path and was whitish in a capture of the old CPU path: that capture had caught a fade; the
emulator shows the bluish screen too.

Not reached: 60 frames shown per second. One frame still costs about 22 ms on the render thread. A helper thread on
core 1 for one engine gained little (17.1 ms against 18.4 ms), most likely because it shares that core with the sound
thread at the same priority. Next candidates: backgrounds and objects drawn by the GPU, a better place for the helper,
or overlapping the 3D preparation with the 2D lines.

## 14. 3DS port, stage 8: about 60 frames shown per second (2026-12-22)

Measurements on the console, gameplay with Yoshi in front of the castle, each from a temporary debug build:

- **Spare time per core** (a lowest-priority counting thread on each core): core 2 (render thread) idle about 30 %,
  core 0 (game) 15 to 30 %, core 1 about 10 %. The render thread took about 22 ms and then waited for the next
  VBlank, so it drew every other one.
- **Parts of a line** (CPU time of both threads): engine A objects 2.1 ms, painting 4 ms, texture writes 4 ms; engine
  B background 5.8 ms (BG3, a rotated 128x128 affine map with a 16-bit map), objects 4.2 ms, painting 4.5 ms,
  texture writes 3.6 ms. All of engine A's objects were below the screen (y 192).

Changes to the line code, each checked on the console against the old code by a debug build that compared every
texel (0 differences over 737 280 lines):

- the engine's values in locals: with `-fno-strict-aliasing` each store to a line buffer made the compiler load them
  again for each pixel;
- objects whose lines are all below the screen are dropped once per frame instead of being tested on every line;
- the texel conversion by two tables (red and green, blue);
- the lines of one row of tiles go to 8 line buffers that stay in the cache, and the texture is written tile by
  tile in memory order: before, each line wrote scattered texels across 64 cache lines of the texture, and the whole
  screen also went through a 192 KB buffer that nothing read;
- the affine 16-bit-map background is drawn once per frame into a 128x128 picture and read once per pixel, instead
  of three dependent reads (map entry, tile, palette) per pixel.

The frame then took about 13 ms on average, but only 44 to 52 frames were shown per second. Two causes, both found
by logging the slow frames:

- **The helper thread on core 1 was held up.** About 20 % of frames took more than 16 ms, with every stage slower. The
  render thread's waits for the helper added up to 0.8 s per 300 frames, the longest 20 ms: core 1 is shared with the
  system, and the helper was stopped while holding a piece of work. Starting the helper on engine B while the render
  thread prepared the 3D, and a version where the render thread no longer waited for a helper that had not started,
  did not change this. Without the helper the frame took 14 ms with almost no slow frames.
- **The game's VBlanks are uneven.** They came 12 to 20 ms apart, so a frame drawn in 14 ms often missed the next one
  and waited for the one after: in the run without the helper, 260 of about 560 VBlanks were skipped and 158 to 165
  frames were shown in 5 s, about 32 per second. The game now takes a snapshot at every VBlank into
  a second buffer (about 1.7 ms of the game thread), and the render thread, done with a frame, goes on at once with
  the newest snapshot.

Result: 295 to 298 frames shown in 5 s (about 60 per second), the game at 59 to 60 frames per second; title, file
select, Peach's letter and gameplay as before (Nds Game Studio fork, `3ds` branch, value `nds_gpu_compose`, this
game only; the line-code changes apply to all games with the same pixels).

## Appendix: how to reproduce

```sh
python3 tools/ndsinfo.py <rom.nds>
python3 <decomp>/tools/gen_tables.py <out>/gen
sh tools/gcc_survey.sh <decomp> <out>/survey <out>/gen       # as is
# re-running on a copy with u64/s64 aligned(4) gives the second row of 3.3
<venv with capstone 5.0.7>/bin/python tools/n2c_lift.py --ngs <nds-game-studio> \
    --recipe <nds-game-studio>/native/games/IREO.json.gz --rom <rom.nds> --out <local dir>   # section 7
# --link and the ASMP recipe build the SM64DS 3dsx of sections 9 and 10 (the fork's 3ds branch checked out;
# devkitARM with libctru, citro3d and picasso, as installed by devkitPro's 3ds-dev group)
```
