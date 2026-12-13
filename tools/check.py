"""Verify the publication tree and reproduce calculations on a temporary copy."""

import argparse
import csv
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

from check_charge_interlock import check_charge_interlock
from kicad_check import ROOT, check_static

RESEARCH = ROOT / "docs/research"
REVIEW = ROOT / "docs/review"
PRIVATE = {
    "private",
    "sources",
    "vendor",
    ".history",
    ".local-history",
    "__pycache__",
    "codex",
    "restricted",
    "archive",
}
DENIED = re.compile(
    r"\.(zip|tar|gz|7z|rar|pdf|docx|xlsx|pptx|key|pem|pfx|p12|crt|lib|dll|exe|so|kicad_prl|bak|rpt|log|raw|pyc)$",
    re.I,
)
PATTERNS = {
    "local path": r"(?i)(?:\b[A-Z]:[\\/](?:Users|Documents and Settings|Program Files)[\\/]|/(?:home|Users)/[\w.-]+/|file:///\w)",
    "private key": r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----",
    "email address": r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
    "credential": r"(?:gh[pousr]_[A-Za-z0-9]{28,}|github_pat_[A-Za-z0-9_]{30,}|(?:AKIA|ASIA)[A-Z0-9]{16}|sk-(?:proj-)?[\w-]{25,}|xox[baprs]-[\w-]{20,}|https?://[^/\s:]+:[^/\s]+@)",
    "credential assignment": r"(?i)(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)\s*[:=]\s*[\x27\x22]?[\w_./-]{8,}",
}


def table(path, sep=","):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream, delimiter=sep))


def scan():
    paths = set(
        subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
        .decode()
        .rstrip("\0")
        .split("\0")
    )
    assert paths and "" not in paths
    assert len({name.casefold() for name in paths}) == len(paths)
    for name in sorted(paths):
        path = ROOT / name
        assert (
            path.is_file()
            and not path.is_symlink()
            and path.resolve().is_relative_to(ROOT)
        ), name
        assert not PRIVATE.intersection(
            name.casefold().split("/")
        ) and not DENIED.search(name), name
        assert not path.name.startswith(".env"), name
        if path.suffix == ".png":
            assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), name
            continue
        text = path.read_text(encoding="utf-8-sig")
        assert "\x00" not in text, name
        if path != Path(__file__).resolve():
            for reason, pattern in PATTERNS.items():
                assert not re.search(pattern, text), (name, reason)
        if path.suffix == ".md":
            for link in re.findall(r"\]\(([^)]+)\)", text):
                url = urlsplit(link.strip("<>"))
                if url.scheme in ("http", "https") or not url.path:
                    continue
                target = (path.parent / unquote(url.path)).resolve()
                rel = target.relative_to(ROOT).as_posix()
                assert rel in paths or (rel + "/README.md") in paths, (name, rel)
        if path.suffix == ".csv":
            delimiter = (
                ";" if path.parent == RESEARCH and ";" in text.splitlines()[0] else ","
            )
            data = table(path, delimiter)
            assert data and all(len(row) == len(data[0]) for row in data), name
    print("PASS tracked files, text patterns, CSV shape and local links", len(paths))


def check_research():
    for pattern, count in [
        ("R38-*.csv", 30),
        ("R39-blocker*.csv", 14),
        ("R51-PAC*.csv", 69),
        ("R51-balancer*.csv", 532),
        ("R49-harness*.csv", 968),
    ]:
        assert len(table(next(RESEARCH.glob(pattern)), ";")) == count + 1, pattern
    for name, count in [("BOM", 74), ("BLOCKER_STATUS", 14), ("SOURCE_REGISTER", 69)]:
        rows = table(REVIEW / (name + ".csv"))[1:]
        assert len(rows) == len({row[0] for row in rows}) == count
    assert all(len(list(RESEARCH.glob(f"R{i:02}-*.md"))) == 1 for i in range(1, 52))
    print("PASS R01–R51, H01 evidence, pin and harness inventories")


def execute(path, *args):
    subprocess.run(
        [sys.executable, "-B", path.name, *args],
        cwd=path.parent,
        check=True,
        timeout=300,
    )


def compare(expected, actual):
    before, after = table(expected), table(actual)
    assert before and before[0] == after[0], expected.name
    for number, (a, b) in enumerate(zip(before, after, strict=True), start=1):
        for x, y in zip(a, b, strict=True):
            if x != y:
                assert math.isclose(float(x), float(y), abs_tol=1e-7, rel_tol=1e-8), (
                    expected.name,
                    number,
                )


def reproduce(full, spice):
    with tempfile.TemporaryDirectory() as tmp:
        review = Path(tmp) / "docs/review"
        shutil.copytree(
            REVIEW, review, ignore=shutil.ignore_patterns("results", "__pycache__")
        )
        shutil.copytree(RESEARCH, review.parent / "research")
        (review / "results").mkdir()
        scripts = review / "scripts"
        if spice:
            execute(scripts / "spice.py")
            execute(scripts / "spice.py", "fine")
            for subdir in ["spice", "spice/fine"]:
                for path in (REVIEW / subdir).glob("*.csv"):
                    compare(path, review / subdir / path.name)
            print("PASS 26 ngspice cases at two time steps")
        execute(scripts / "policy.py")
        if full:
            for name in ["analysis", "verification", "checks", "pad_review", "plots"]:
                execute(scripts / (name + ".py"))
        expected = (
            {p.name for p in (REVIEW / "results").glob("*.csv")}
            if full
            else {"policy.csv"}
        )
        assert expected == {p.name for p in (review / "results").glob("*.csv")}
        for name in sorted(expected):
            compare(REVIEW / "results" / name, review / "results" / name)
        if full:
            compare(REVIEW / "audit/gaps.csv", review / "audit/gaps.csv")
        print("PASS recomputed results", len(expected))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run tests without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--full", action="store_true", help="Recompute all analytical results"
    )
    parser.add_argument(
        "--spice",
        action="store_true",
        help="Also rerun ngspice on Windows with the local TI model",
    )
    args = parser.parse_args()
    scan()
    check_static()
    check_research()
    for name in [
        "R29-arbiter-model.py",
        "R31-R34-host-model.py",
        "R45-host-policy.py",
        "R48-R50-host-contract.py",
        "R51-host-interlock-check.py",
    ]:
        execute(RESEARCH / name)
    check_charge_interlock()
    for name in ("pac", "harness"):
        execute(ROOT / "docs/platform" / (name + ".py"))
    reproduce(args.full or args.spice, args.spice)
    print(
        "Host checks only. Electrical safety and hardware operation remain unverified."
    )
