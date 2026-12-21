# nds2cia

Research and experiments on running Nintendo DS games natively on the 3DS (without an emulator).

- [docs/RESEARCH.md](docs/RESEARCH.md): research report on static compilation (native ports)
- `tools/ndsinfo.py`: prints a ROM's header, ARM9/ARM7 and overlay table (writes nothing)
- `tools/gcc_survey.sh`: syntax-checks a dsd/mwcc-style decompilation with devkitARM GCC and records the first error of each file
- `tools/n2c_lift.py`: translates a game with Nds Game Studio's `arm2c.py` (recipe + ROM) and compiles the C for the 3DS with devkitARM (stage 1 of the port; output stays local)
- `port/`: the 3DS changes to Nds Game Studio's `nitro-pc` runtime (`nitro-pc.patch`, applied by `tools/n2c_lift.py` to a copy) and the commit they were made for
- `experiments/memprobe`: console probe that checks whether a 3DS app can place memory and code at DS addresses

This repository contains no game code or data. ROMs and everything derived from them stay on the local machine.
