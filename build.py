#!/usr/bin/env python3
"""Builds Helix's tree-sitter grammars for one platform, for Wyrd to download.

    build.py HELIX_CHECKOUT OUT_DIR --target TARGET [--only NAME ...] [--cache DIR]
    build.py HELIX_CHECKOUT OUT_DIR --queries
    build.py HELIX_CHECKOUT OUT_DIR --themes

HELIX_CHECKOUT needs `languages.toml` and, with --queries, `runtime/queries`.
OUT_DIR receives grammars-TARGET.tar.gz with one shared library per grammar and
THIRD_PARTY_LICENSES.txt holding each grammar's license. With --queries it receives
queries.tar.gz with Helix's queries and license instead, and with --themes
themes.tar.gz with Helix's themes (`runtime/themes`) and license. Grammars that
fail to build are listed and skipped.

With --cache, each compiled grammar is kept in DIR under a key made of its source,
revision, platform and compiler, and reused by later runs, so a release rebuilds only
the grammars that changed. Entries a run did not need are removed, which keeps the
cache from growing; a grammar that failed is never cached, so it is retried.

The compile commands follow `build_tree_sitter_library` in Helix's
helix-loader/src/grammar.rs, which Wyrd's own fallback uses as well.
"""

import argparse
import concurrent.futures
import gzip
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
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


# Bumped when the compile commands above change, so old cache entries are dropped.
RECIPE = "1"


def compiler_id():
    """Which compiler builds, so a new compiler on the runner rebuilds everything."""
    command = ["cl"] if WINDOWS else [os.environ.get("CXX", "c++"), "--version"]
    try:
        shown = subprocess.run(command, capture_output=True, text=True, errors="replace")
    except OSError:
        return ""
    lines = (shown.stdout + shown.stderr).strip().splitlines()
    return lines[0] if lines else ""


def cache_key(entry, target, compiler):
    source = entry["source"]
    parts = [RECIPE, target, compiler, entry["name"], source["git"], source["rev"],
             source.get("subpath", "")]
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:32]


def build(entry, out_dir, work_root, cache=None):
    """Returns (name, error lines or None, license text or None). With `cache`, a
    (folder, key) pair, a grammar built before is copied instead of compiled."""
    name = entry["name"]
    source = entry["source"]
    if cache:
        folder, key = cache
        library, notice = folder / f"{key}.{EXTENSION}", folder / f"{key}.license"
        if library.exists() and notice.exists():
            shutil.copyfile(library, out_dir / f"{name}.{EXTENSION}")
            return name, None, notice.read_text(encoding="utf-8") or None
    work = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=work_root))
    try:
        fetch(source["git"], source["rev"], work / "repo")
        subpath = source.get("subpath", "")
        license = license_text(work / "repo", subpath)
        built = out_dir / f"{name}.{EXTENSION}"
        compile_grammar(work / "repo" / subpath / "src", built, name, work)
        if cache:
            # The library gets its final name last, so an interrupted run never
            # leaves half an entry that looks complete.
            notice.write_text(license or "", encoding="utf-8")
            partial = folder / f"{key}.partial"
            shutil.copyfile(built, partial)
            partial.replace(library)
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


def archive(path, files):
    """A reproducible tar.gz of (name in archive, file) pairs."""
    def plain(info):
        info.mtime = 0
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.mode = 0o644
        return info

    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for name, file in sorted(files):
                tar.add(file, arcname=name, recursive=False, filter=plain)


def main():
    args = argparse.ArgumentParser()
    args.add_argument("helix", type=Path)
    args.add_argument("out", type=Path)
    args.add_argument("--only", nargs="*")
    args.add_argument("--queries", action="store_true")
    args.add_argument("--themes", action="store_true")
    args.add_argument("--target")
    args.add_argument("--jobs", type=int, default=8)
    args.add_argument("--cache", type=Path,
                      help="folder that keeps compiled grammars between runs")
    args = args.parse_args()
    if WINDOWS and not shutil.which("cl"):
        os.environ.update(msvc_environment())
    # Compilers run inside temporary folders, so paths must not be relative.
    args.helix = args.helix.resolve()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)

    if args.queries:
        root = args.helix / "runtime" / "queries"
        files = [(p.relative_to(root).as_posix(), p) for p in root.rglob("*.scm")]
        files.append(("LICENSE-helix.txt", args.helix / "LICENSE"))
        archive(args.out / "queries.tar.gz", files)
        return
    if args.themes:
        # Only the theme files themselves, flat, which is all Wyrd unpacks.
        root = args.helix / "runtime" / "themes"
        files = [(p.name, p) for p in root.glob("*.toml")]
        files.append(("LICENSE-helix.txt", args.helix / "LICENSE"))
        archive(args.out / "themes.tar.gz", files)
        return
    if not args.target:
        sys.exit("--target is needed to name the archive")

    # Windows would read with its legacy code page; Helix's files are UTF-8.
    config = tomllib.loads((args.helix / "languages.toml").read_text(encoding="utf-8"))
    grammars = [g for g in config["grammar"] if "git" in g["source"]]
    if args.only:
        grammars = [g for g in grammars if g["name"] in args.only]
    work_root = Path(tempfile.mkdtemp(prefix="grammars-"))
    libraries = work_root / "lib"
    libraries.mkdir()
    failed = []
    licenses = {}
    keys = {}
    if args.cache:
        args.cache = args.cache.resolve()
        args.cache.mkdir(parents=True, exist_ok=True)
        compiler = compiler_id()
        keys = {g["name"]: (args.cache, cache_key(g, args.target, compiler)) for g in grammars}
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for name, error, license in pool.map(
                lambda g: build(g, libraries, work_root, keys.get(g["name"])), grammars):
            if error:
                failed.append(name)
                print(f"failed: {name}: {' '.join(error)}", file=sys.stderr)
            else:
                licenses[name] = license
    if args.cache and not args.only:
        wanted = {key for _, key in keys.values()}
        for stale in args.cache.iterdir():
            if stale.stem not in wanted:
                stale.unlink()
    write_licenses(libraries, grammars, licenses)
    archive(args.out / f"grammars-{args.target}.tar.gz",
            [(p.name, p) for p in libraries.iterdir()])
    shutil.rmtree(work_root, ignore_errors=True)
    print(f"built {len(grammars) - len(failed)} of {len(grammars)} grammars")


if __name__ == "__main__":
    main()
