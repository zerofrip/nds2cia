#!/usr/bin/env python3
"""ndsinfo.py <rom.nds>: header, ARM9/ARM7 binaries and overlay table of a Nintendo DS ROM (prints facts only, writes nothing)."""
import hashlib, struct, sys

def u32(b, o): return struct.unpack_from('<I', b, o)[0]

def main(path):
    rom = open(path, 'rb').read()
    h = rom[:0x200]
    title = h[0:12].rstrip(b'\0').decode('ascii', 'replace')
    code = h[12:16].decode('ascii', 'replace')
    unit = h[0x12]
    print(f'title {title!r} code {code} unitcode {unit:#x} ({["NDS","?","NDS+DSi","DSi only"][unit] if unit < 4 else "?"}) size {len(rom):#x}')
    print(f'sha1 {hashlib.sha1(rom).hexdigest()}')
    a9o, a9e, a9r, a9s = u32(h, 0x20), u32(h, 0x24), u32(h, 0x28), u32(h, 0x2C)
    a7o, a7e, a7r, a7s = u32(h, 0x30), u32(h, 0x34), u32(h, 0x38), u32(h, 0x3C)
    print(f'arm9 rom {a9o:#x} entry {a9e:#010x} ram {a9r:#010x} size {a9s:#x}')
    print(f'arm7 rom {a7o:#x} entry {a7e:#010x} ram {a7r:#010x} size {a7s:#x}')
    fnt_o, fnt_s, fat_o, fat_s = u32(h, 0x40), u32(h, 0x44), u32(h, 0x48), u32(h, 0x4C)
    ov9_o, ov9_s, ov7_o, ov7_s = u32(h, 0x50), u32(h, 0x54), u32(h, 0x58), u32(h, 0x5C)
    nfiles = fat_s // 8
    print(f'files {nfiles}, used rom size {u32(h, 0x80):#x}')
    fat = [struct.unpack_from('<II', rom, fat_o + 8 * i) for i in range(nfiles)]
    for name, o, s in (('arm9', ov9_o, ov9_s), ('arm7', ov7_o, ov7_s)):
        n = s // 32; tot_ram = tot_file = comp = 0
        for i in range(n):
            oid, ram, rsz, bss, sb, se, fid, flags = struct.unpack_from('<8I', rom, o + 32 * i)
            st, en = fat[fid]
            tot_ram += rsz + bss; tot_file += en - st; comp += (flags >> 24) & 1
        print(f'{name} overlays {n}: ram {tot_ram:#x} (with bss), files {tot_file:#x}, compressed {comp}')
        if name == 'arm9' and n:
            rams = sorted({struct.unpack_from('<I', rom, o + 32 * i + 4)[0] for i in range(n)})
            print(f'  load addresses ({len(rams)} distinct): ' + ' '.join(f'{r:#x}' for r in rams[:12]) + (' ...' if len(rams) > 12 else ''))
    if unit & 2:
        a9io, a9is, a9ir = u32(h, 0x1C0), u32(h, 0x1CC), u32(h, 0x1C8)
        print(f'dsi arm9i rom {a9io:#x} ram {a9ir:#010x} size {a9is:#x}')

if __name__ == '__main__':
    main(sys.argv[1])
