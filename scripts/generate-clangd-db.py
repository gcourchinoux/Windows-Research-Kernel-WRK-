#!/usr/bin/env python3
"""Generate a clangd compile_commands.json database for the WRK sources."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path


IGNORED_DIRECTORIES = {
    ".git",
    ".vs",
    "build",
    "node_modules",
    "obj",
    "objfre",
    "objchk",
}


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--arch", choices=("x86", "amd64"), default="amd64")
    parser.add_argument(
        "--platform",
        choices=("windows", "linux"),
        default="windows",
        help="Host platform used to choose clang-cl or clang (default: windows).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    root = args.root.resolve()
    wrk = root / "WRK-v1.2"

    if not wrk.is_dir():
        print(f"WRK source directory not found: {wrk}", file=sys.stderr)
        return 1

    if args.platform == "windows":
        compiler = shutil.which("clang-cl.exe") or shutil.which("clang-cl")
        if compiler is None:
            print(
                "clang-cl was not found in PATH. Install LLVM and add clang-cl.exe "
                "to the Windows PATH.",
                file=sys.stderr,
            )
            return 1
        compiler_args = [
            f"/clang:--target={'x86_64' if args.arch == 'amd64' else 'i686'}-pc-windows-msvc",
            "/clang:-fms-compatibility",
            "/clang:-fms-extensions",
            "/clang:-fdeclspec",
        ]
        include_prefix = "/I"
        define_prefix = "/D"
    else:
        compiler = shutil.which("clang")
        if compiler is None:
            print("clang was not found in PATH. Install it with: sudo dnf install clang", file=sys.stderr)
            return 1
        compiler_args = [
            f"--target={'x86_64' if args.arch == 'amd64' else 'i686'}-pc-windows-msvc",
            "-fms-compatibility",
            "-fms-extensions",
            "-fdeclspec",
        ]
        include_prefix = "-I"
        define_prefix = "-D"

    if args.arch == "amd64":
        architecture_defines = ["_M_AMD64=1", "_AMD64_=1", "AMD64"]
    else:
        architecture_defines = ["_M_IX86=1", "_X86_=1", "X86"]

    common_defines = [
        "NT",
        "_NTSYSTEM_=1",
        "_KERNEL_MODE=1",
        "UNICODE",
        "_UNICODE",
        "WIN32",
        "WINNT",
    ]

    include_dirs: set[Path] = set()
    preferred_includes = (
        "public",
        "public/sdk/inc",
        "public/internal/base/inc",
        "public/internal/sdk/inc",
        "base/ntos",
        "base/ntos/inc",
    )
    for relative_path in preferred_includes:
        path = wrk / relative_path
        if path.is_dir():
            include_dirs.add(path)

    for directory, directories, _files in os.walk(wrk):
        directories[:] = [
            name for name in directories
            if name.lower() not in IGNORED_DIRECTORIES
        ]
        directory_path = Path(directory)
        if directory_path.name.lower() in {"inc", "include"}:
            include_dirs.add(directory_path)

    entries: list[dict[str, object]] = []
    for directory, directories, files in os.walk(wrk):
        directories[:] = [
            name for name in directories
            if name.lower() not in IGNORED_DIRECTORIES
        ]

        for filename in files:
            if not filename.lower().endswith((".c", ".cpp")):
                continue

            source = (Path(directory) / filename).resolve()
            arguments = [
                compiler,
                *compiler_args,
                *(f"{define_prefix}{definition}" for definition in architecture_defines + common_defines),
            ]
            for include_dir in sorted(include_dirs, key=str):
                arguments.extend((include_prefix, str(include_dir)))
            arguments.extend(("-c", str(source)))

            entries.append({
                "directory": str(wrk),
                "arguments": arguments,
                "file": str(source),
            })

    output = root / "compile_commands.json"
    with output.open("w", encoding="utf-8") as handle:
        json.dump(entries, handle, indent=2)
        handle.write("\n")

    print(f"Generated {output}")
    print(f"{len(entries)} C/C++ entries generated for {args.arch} ({args.platform})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
