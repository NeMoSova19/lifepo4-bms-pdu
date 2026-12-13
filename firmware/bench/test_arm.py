"""Cross-build and run only in an emulator with no peripheral mappings."""

import argparse
import hashlib
import struct
import subprocess
import tempfile
from pathlib import Path

import unicorn as u
from unicorn.arm_const import UC_ARM_REG_SP

HERE = Path(__file__).resolve().parent


def run(toolbin):
    def tool(name, *args):
        return subprocess.check_output(
            [toolbin / ("arm-none-eabi-" + name), *args], cwd=work
        )

    cpu = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_THUMB | u.UC_MODE_MCLASS)
    with tempfile.TemporaryDirectory() as work:
        flags = [
            "-mcpu=cortex-m4",
            "-mthumb",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-ffreestanding",
            "-O2",
        ]
        tool("gcc", *flags, "-c", HERE / "h04.c", "-o", "monitor.o")
        assert not tool("nm", "-u", "monitor.o").strip()
        tool(
            "gcc",
            *flags,
            "-DH04_SYNTHETIC",
            "-nostdlib",
            "-Wl,--build-id=none",
            "-T",
            HERE / "bench.ld",
            HERE / "h04.c",
            "-o",
            "test.elf",
        )
        tool("objcopy", "-O", "binary", "test.elf", "test.bin")
        blob = (Path(work) / "test.bin").read_bytes()
        sp, pc = struct.unpack_from("<II", blob)
        symbols = {
            f[2]: int(f[0], 16)
            for f in (
                line.split() for line in tool("nm", "test.elf").decode().splitlines()
            )
            if len(f) == 3
        }
        assert pc == symbols["start"] | 1 and sp == 0x20008000
        assert {"qualify", "capture", "result", "sample"} <= symbols.keys()
        cpu.mem_map(0, 131072, u.UC_PROT_READ | u.UC_PROT_EXEC)
        cpu.mem_write(0, blob)
        cpu.mem_map(0x20000000, 32768, u.UC_PROT_READ | u.UC_PROT_WRITE)
        cpu.reg_write(UC_ARM_REG_SP, sp)
        cpu.emu_start(pc, 0x1FFFF, count=50000)
        result = struct.unpack("<I", cpu.mem_read(symbols["result"], 4))[0]
        assert result == 0x4804CAFE, result
        print(
            "PASS 20 synthetic ARM checks", len(blob), hashlib.sha256(blob).hexdigest()
        )
        return blob


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    p = argparse.ArgumentParser()
    p.add_argument("toolbin", type=Path)
    binpath = p.parse_args().toolbin.resolve()
    assert run(binpath) == run(binpath)
