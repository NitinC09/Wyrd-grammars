#!/usr/bin/env python3
"""Builds Helix's tree-sitter grammars for one platform, for Wyrd to download.

    build.py HELIX_CHECKOUT OUT_DIR [--only NAME ...] [--queries]

HELIX_CHECKOUT needs `languages.toml` and, with --queries, `runtime/queries`.
OUT_DIR receives one shared library per grammar, THIRD_PARTY_LICENSES.txt with each
grammar's license, and SHA256SUMS. With --queries it receives queries.bundle and
Helix's license instead. Grammars that fail to build are listed and skipped.

The compile commands follow `build_tree_sitter_library` in Helix's
helix-loader/src/grammar.rs, which Wyrd's own fallback uses as well.
"""

import argparse
import concurrent.futures
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

WINDOWS = platform.system() == "Windows"
MACOS = platform.system() == "Darwin"
EXTENSION = "dll" if WINDOWS else "dylib" if MACOS else "so"


def msvc_environment():
    """The environment of a Visual Studio developer prompt, found with vswhere, so
    `cl` works without a separate setup step."""
    program_files = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    vswhere = Path(program_files) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    install = subprocess.run(
        [str(vswhere), "-latest", "-products", "*", "-property", "installationPath",
         "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"],
        check=True, capture_output=True, text=True, errors="replace").stdout.strip()
    vcvars = Path(install) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
    shown = subprocess.run(f'call "{vcvars}" >nul && set', shell=True,
                           check=True, capture_output=True, text=True, errors="replace").stdout
    return dict(line.split("=", 1) for line in shown.splitlines() if "=" in line)


def run(args, cwd=None):
    # Compiler messages are only shown, so undecodable bytes are replaced.
    subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True, errors="replace")


def fetch(remote, rev, into):
    into.mkdir(parents=True)
    run(["git", "init", "-q"], into)
    run(["git", "fetch", "-q", "--depth", "1", "--", remote, rev], into)
    run(["git", "checkout", "-q", "FETCH_HEAD"], into)


def compile_grammar(src, out, name, work):
    parser = src / "parser.c"
    scanners = [src / f for f in ("scanner.c", "scanner.cc") if (src / f).exists()]
    scanner = scanners[0] if scanners else None
    if WINDOWS:
        cmd = ["cl", "/nologo", "/LD", "/O2", "/I", str(src), "/utf-8", "/std:c11"]
        if scanner and scanner.suffix == ".cc":
            obj = work / f"{name}_scanner.obj"
            run(["cl", "/nologo", "/O2", "/I", str(src), "/utf-8", "/std:c++14",
                 f"/Fo{obj}", "/c", str(scanner)], work)
            cmd.append(str(obj))
        elif scanner:
            cmd.append(str(scanner))
        cmd += [str(parser), "/link", f"/out:{out}"]
        run(cmd, work)
        return
    cc = os.environ.get("CC", "cc")
    cxx = os.environ.get("CXX", "c++")
    cmd = [cxx, "-O3", "-fPIC", "-shared", "-fno-exceptions", "-I", str(src), "-o", str(out)]
    if scanner and scanner.suffix == ".cc":
        obj = work / f"{name}_scanner.o"
        run([cxx, "-O3", "-fPIC", "-fno-exceptions", "-I", str(src), "-std=c++14",
             "-c", str(scanner), "-o", str(obj)], work)
        cmd.append(str(obj))
    elif scanner:
        cmd += ["-xc", "-std=c11", str(scanner)]
    cmd += ["-xc", "-std=c11", str(parser)]
    if not MACOS:
        cmd.append("-Wl,-z,relro,-z,now")
    if not (scanner and scanner.suffix == ".cc"):
        cmd[0] = cc
    run(cmd, work)


def license_text(repo, subpath):
    """The grammar's license file, looked for next to the grammar, then at the root."""
    for folder in (repo / subpath, repo):
        for path in sorted(folder.glob("*")):
            upper = path.name.upper()
            if path.is_file() and (upper.startswith("LICEN") or upper.startswith("COPYING")):
                return path.read_text(encoding="utf-8", errors="replace").strip()
    return None


def build(entry, out_dir, work_root):
    """Returns (name, error lines or None, license text or None)."""
    name = entry["name"]
    source = entry["source"]
    work = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=work_root))
    try:
        fetch(source["git"], source["rev"], work / "repo")
        subpath = source.get("subpath", "")
        license = license_text(work / "repo", subpath)
        compile_grammar(work / "repo" / subpath / "src", out_dir / f"{name}.{EXTENSION}", name, work)
        return name, None, license
    except subprocess.CalledProcessError as err:
        return name, (err.stderr or err.stdout or str(err)).strip().splitlines()[-1:], None
    except OSError as err:
        return name, [str(err)], None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def write_licenses(out_dir, grammars, licenses):
    """Each grammar keeps its own license; the notices travel with the binaries."""
    parts = ["Third-party licenses\n\nThe grammars in this release were compiled from the\n"
             "sources below, at the revisions pinned by Helix's languages.toml.\n"]
    for entry in sorted(grammars, key=lambda g: g["name"]):
        name = entry["name"]
        if name not in licenses:
            continue
        source = entry["source"]
        text = licenses[name] or "No license file was found in this repository."
        parts.append(f"\n{'=' * 78}\n{name}\n{source['git']} at {source['rev']}\n{'=' * 78}\n\n{text}\n")
    (out_dir / "THIRD_PARTY_LICENSES.txt").write_text("".join(parts), encoding="utf-8")


def bundle_queries(helix, out_dir):
    """All query files in one file: for each, its path, byte length and bytes."""
    root = helix / "runtime" / "queries"
    with open(out_dir / "queries.bundle", "wb") as bundle:
        bundle.write(b"wyrd-queries 1\n")
        for path in sorted(root.rglob("*.scm")):
            data = path.read_bytes()
            rel = path.relative_to(root).as_posix().encode()
            bundle.write(rel + b"\n" + str(len(data)).encode() + b"\n" + data + b"\n")


def checksums(out_dir):
    lines = []
    for path in sorted(out_dir.iterdir()):
        if path.name != "SHA256SUMS":
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            lines.append(f"{digest}  {path.name}\n")
    (out_dir / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")


def main():
    args = argparse.ArgumentParser()
    args.add_argument("helix", type=Path)
    args.add_argument("out", type=Path)
    args.add_argument("--only", nargs="*")
    args.add_argument("--queries", action="store_true")
    args.add_argument("--jobs", type=int, default=8)
    args = args.parse_args()
    if WINDOWS and not shutil.which("cl"):
        os.environ.update(msvc_environment())
    # Compilers run inside temporary folders, so paths must not be relative.
    args.helix = args.helix.resolve()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)

    if args.queries:
        bundle_queries(args.helix, args.out)
        shutil.copy(args.helix / "LICENSE", args.out / "LICENSE-helix.txt")
        checksums(args.out)
        return

    # Windows would read with its legacy code page; Helix's files are UTF-8.
    config = tomllib.loads((args.helix / "languages.toml").read_text(encoding="utf-8"))
    grammars = [g for g in config["grammar"] if "git" in g["source"]]
    if args.only:
        grammars = [g for g in grammars if g["name"] in args.only]
    work_root = Path(tempfile.mkdtemp(prefix="grammars-"))
    failed = []
    licenses = {}
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for name, error, license in pool.map(lambda g: build(g, args.out, work_root), grammars):
            if error:
                failed.append(name)
                print(f"failed: {name}: {' '.join(error)}", file=sys.stderr)
            else:
                licenses[name] = license
    shutil.rmtree(work_root, ignore_errors=True)
    write_licenses(args.out, grammars, licenses)
    checksums(args.out)
    print(f"built {len(grammars) - len(failed)} of {len(grammars)} grammars")


if __name__ == "__main__":
    main()
