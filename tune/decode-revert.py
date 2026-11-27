#!/usr/bin/env python3
r"""
decode-revert.py - decode the ReadParam sub-1 output block (StructDspCfg.memOut) for
ALL FOUR memories from a saved live body, so polarity can be confirmed without hardware.

Why this exists (2026-10-25):
  DSB\OPEN-QUESTIONS.md Q6 recorded that "no tool here reads offset +2", which is what kept
  the polarity claim in DSB\TUNE-PLAYBOOK.md sec 9.0.2 marked assumed. That claim is wrong:
  load-tune.ps1:120, load-tune-jump.ps1:175 and load-tune-bank.ps1:185 all read byte 1762
  (mem 1 revert) from a LIVE /api/dspcfg body and fail the load if it is non-zero. They just
  assert it rather than report it, and they only look at memory 1.
  This script reports all four memories, from bodies already captured on disk.

Layout, confirmed first-hand in src\Protocol.cs:400-427 and asserted by src\Program.cs:75-83:
  StructDspCfg = hasInitFlag(4) + inputCfg[6](6*68) + mixData(1280) + memOut[4](4*68) + mGroupVolumePath(4)
  -> memOut[0] at 1692, memOut[1] at 1760, memOut[2] at 1828, memOut[3] at 1896
  DspOutMem (68 bytes): enableOutput u16 @0, revertOutput u16 @2, gainIntValue u16[16] @4,
                        delayIntValue u16[16] @36
  gain dB  = -u16 / 10        delay ms = u16 / 100
  polarity bit i = revertOutput & (1<<i)      mute bit i = !(enableOutput & (1<<i))

Usage:
  python tune\decode-revert.py evidence\dspcfg-2026-10-16.json [more files...]

Exit 0 always: this is a reporting tool, not a gate. The gate is load-tune*.ps1.
"""
import io
import json
import os
import struct
import sys

MEMOFF = [1692, 1760, 1828, 1896]
OUTPATHS = 8  # the rig has eight outputs; the struct carries sixteen


def load_body(path):
    raw = io.open(path, encoding="utf-8-sig", errors="replace").read()
    raw = raw.strip()
    try:
        obj = json.loads(raw)
    except ValueError:
        return None, "not JSON"
    if isinstance(obj, dict) and obj.get("bodyHex"):
        return bytes.fromhex(obj["bodyHex"]), None
    return None, "JSON has no bodyHex"


def decode(body, mem):
    base = MEMOFF[mem]
    if base + 68 > len(body):
        return None
    enable, revert = struct.unpack_from("<HH", body, base)
    gain = struct.unpack_from("<16H", body, base + 4)
    delay = struct.unpack_from("<16H", body, base + 36)
    return enable, revert, gain, delay


def main(argv):
    files = argv[1:]
    if not files:
        files = ["evidence/dspcfg-2026-10-16.json"]
    status = 0
    for path in files:
        print("=" * 78)
        print(path)
        body, err = load_body(path)
        if body is None:
            print("  SKIP: " + err)
            status = 1
            continue
        print("  body %d bytes" % len(body))
        for mem in range(4):
            d = decode(body, mem)
            if d is None:
                print("  mem %d: body too short" % mem)
                status = 1
                continue
            enable, revert, gain, delay = d
            inv = [i for i in range(OUTPATHS) if revert & (1 << i)]
            muted = [i for i in range(OUTPATHS) if not (enable & (1 << i))]
            gs = " ".join("p%d=%.1f" % (i, -gain[i] / 10.0) for i in range(OUTPATHS))
            ds = " ".join("p%d=%.2f" % (i, delay[i] / 100.0) for i in range(OUTPATHS))
            print("  mem %d  enable=0x%04X  revert=0x%04X  %s"
                  % (mem, enable, revert,
                     "ALL NORMAL" if not inv else "INVERTED p" + ",p".join(str(i) for i in inv)))
            if muted:
                print("        muted: p" + ",p".join(str(i) for i in muted))
            print("        gain dB  " + gs)
            print("        delay ms " + ds)
            if revert != 0:
                print("        ** polarity bit set on a live read **")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
