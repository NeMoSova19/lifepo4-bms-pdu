"""Offline build check for an authorized, locally supplied Qorvo example archive."""

import argparse
import csv
import hashlib
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ARCHIVE = "9442bfcadd6f10e88e7d06664392d8600760861932f22577c0ff533fe1766bc0"
CASES = [
    "SSP",
    "PAC_DRIVER_CONTROL",
    "PAC_IADC_CONVERSION",
    "PAC_SCP",
    "PAC_OCC",
    "PAC_OCD",
    "PAC_AFE_WWDT",
]


def build(root, tools, case):
    def run(program, *args):
        return subprocess.check_output(
            [tools / ("arm-none-eabi-" + program), *args], cwd=root
        )

    project = root / "eclipse_proj"
    manifest = ET.parse(project / ".project")
    files = [
        node.text.split("/", 1)[1]
        for node in manifest.iter("locationURI")
        if node.text.endswith(".c")
    ]
    files += ["eclipse_proj/stdio/printf.c", "eclipse_proj/syscalls/syscalls.c"]
    # v1.1.0 declares the A2 folder in Eclipse but omits both C source links.
    if case == "PAC_DRIVER_CONTROL":
        files += sorted(
            p.relative_to(root).as_posix()
            for p in (root / "src/A2_pac_driver_control").glob("*.c")
        )
    include = [
        ".",
        "eclipse_proj",
        "eclipse_proj/cmsis_core",
        "pac_m4_sdk",
        "pac_m4_sdk/boot_gcc",
        "pac_m4_sdk/device",
        "pac_m4_sdk/driver",
        "pac_m4_sdk/peripheral",
        "src",
    ]
    include += sorted(
        p.relative_to(root).as_posix() for p in (root / "src").iterdir() if p.is_dir()
    )
    flags = [
        "-mcpu=cortex-m4",
        "-mthumb",
        "-mfpu=fpv4-sp-d16",
        "-mfloat-abi=hard",
        "-std=gnu11",
        "-O3",
        "-fsigned-char",
        "-ffunction-sections",
        "-fdata-sections",
        "-D__ECLIPSE__",
        "-Wall",
        "-Wno-format",
        "-nostartfiles",
        "--specs=nosys.specs",
        "-Wl,--gc-sections,-Map=image.map",
        "-Teclipse_proj/pac25xxx.ld",
    ]
    run("gcc", *flags, *["-I" + p for p in include], *files, "-lm", "-o", "image.elf")
    run("objcopy", "-O", "binary", "image.elf", "image.bin")
    run("objcopy", "-O", "ihex", "image.elf", "image.hex")
    binary = (root / "image.bin").read_bytes()
    sp, pc = struct.unpack_from("<II", binary)
    symbols = {}
    for line in run("nm", "image.elf").decode().splitlines():
        fields = line.split()
        if len(fields) == 3:
            symbols[fields[2]] = int(fields[0], 16)
    entry = "ssp_app" if case == "SSP" else case.lower() + "_test"
    if (
        entry not in symbols
        or "main" not in symbols
        or pc != symbols["Reset_Handler"] | 1
    ):
        raise ValueError(f"{case}: wrong entry or reset vector")
    if not (
        0 < pc < len(binary) <= 131072 and 0x20000000 < sp <= 0x20008000 and sp % 8 == 0
    ):
        raise ValueError(f"Check map: bytes={len(binary)}, SP={sp:#x}, PC={pc:#x}")
    text, data, bss = map(int, run("size", "image.elf").splitlines()[-1].split()[:3])
    return [case, text, data, bss, hex(sp), hex(pc), hashlib.sha256(binary).hexdigest()]


def check(archive, tools, cases):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "case",
            "text_B",
            "data_B",
            "bss_B",
            "initial_sp",
            "reset_vector",
            "binary_sha256",
        ]
    )
    with archive.open("rb") as stream, tempfile.TemporaryDirectory() as tmp:
        if hashlib.file_digest(stream, "sha256").hexdigest() != ARCHIVE:
            raise ValueError("Expected the reviewed PAC25xxx examples v1.1.0 ZIP")
        with zipfile.ZipFile(stream) as z:
            z.extractall(tmp)
        root = (
            Path(tmp) / "pac25xxx_example_code_v1.1.0" / "pac25xxx_peripheral_examples"
        )
        config = root / "src/config.h"
        original = config.read_bytes()
        for case in cases:
            if case != "SSP":
                # Only change the example selector in the disposable copy.
                config.write_bytes(
                    original.replace(b"SSP_TEST", case.encode() + b"_TEST", 1)
                )
            else:
                config.write_bytes(original)
            writer.writerow(build(root, tools, case))
            sys.stdout.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "bin", type=Path, help="directory with arm-none-eabi-gcc and binutils"
    )
    parser.add_argument("--case", choices=CASES)
    args = parser.parse_args()
    check(args.archive, args.bin.resolve(), [args.case] if args.case else CASES)
