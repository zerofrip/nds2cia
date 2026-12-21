# nds2cia

Research and experiments on running Nintendo DS games natively on the 3DS (without an emulator).

- [docs/RESEARCH.md](docs/RESEARCH.md): research report on static compilation (native ports)
- `tools/ndsinfo.py`: prints a ROM's header, ARM9/ARM7 and overlay table (writes nothing)
- `tools/gcc_survey.sh`: syntax-checks a dsd/mwcc-style decompilation with devkitARM GCC and records the first error of each file
- `tools/n2c_lift.py`: translates a game with Nds Game Studio's `arm2c.py` (recipe + ROM), compiles the C for the 3DS with devkitARM and, with `--link`, builds a 3dsx (the runtime comes from the `3ds` branch of the zerofrip/nds-game-studio fork; output stays local)
- `experiments/memprobe`: console probe that checks whether a 3DS app can place memory and code at DS addresses

This repository contains no game code or data. ROMs and everything derived from them stay on the local machine.
