"""Map possible pytest prepend/append import collisions without importing tests."""
import argparse
from collections import defaultdict
from fnmatch import fnmatchcase
from functools import lru_cache
import json
from pathlib import Path
import stat
import sys

PATTERNS = ("test_*.py", "*_test.py")
EXCLUDE = (".*", "__pycache__", "build", "dist", "node_modules", "venv", "env",
           "CVS", "_darcs", "*.egg", "{arch}")


def mode(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
        raise ValueError(f"Review link or reparse point: {path.name}")
    return info.st_mode


def matches(name, patterns):
    return any(fnmatchcase(name, pattern) for pattern in patterns)


def expand(root, spec):
    if not spec or "\\" in spec or ":" in spec or spec.startswith("/"):
        raise ValueError("Use relative testpaths with forward slashes")
    parts = [part for part in spec.split("/") if part not in ("", ".")]
    if ".." in parts or (parts and parts[-1] == "**"):
        raise ValueError("Use directory patterns without .. or terminal **")
    results = set()
    pending = [(root, 0)]
    visited = set()
    while pending:
        folder, i = pending.pop()
        if (folder, i) in visited:
            continue
        visited.add((folder, i))
        if i == len(parts):
            results.add(folder)
            continue
        part = parts[i]
        recursive = part == "**"
        if recursive:
            pending.append((folder, i + 1))
        for entry in folder.iterdir():
            if entry.name.startswith(".") and not part.startswith("."):
                continue
            if not fnmatchcase(entry.name, part):
                continue
            if stat.S_ISDIR(mode(entry)):
                pending.append((entry, i if recursive else i + 1))
            elif i + 1 == len(parts):
                raise ValueError("Only directory testpaths are supported")
    return results


def analyze(root, patterns=PATTERNS, exclude=(), testpaths=()):
    root = Path(root).absolute()
    if not stat.S_ISDIR(mode(root)):
        raise ValueError("Expected a directory")

    root = root.resolve(strict=True)

    @lru_cache(maxsize=None)
    def package(folder):
        if not folder.name.isidentifier():
            return False
        try:
            return stat.S_ISREG(mode(folder / "__init__.py"))
        except FileNotFoundError:
            return False

    def label(path):
        try:
            return path.relative_to(root).as_posix()
        except ValueError:
            return "/".join([".."] * len(root.relative_to(path).parts))

    modules = defaultdict(list)
    packages = defaultdict(set)
    selection = {}
    starts = set()
    for spec in testpaths:
        targets = expand(root, spec)
        selection[spec] = sorted(label(path) for path in targets)
        starts.update(targets)
    pending = sorted(starts or {root})
    visited = set()
    while pending:
        folder = pending.pop()
        if folder in visited:
            continue
        visited.add(folder)
        for path in folder.iterdir():
            if matches(path.name, (*EXCLUDE, *exclude)):
                continue
            kind = mode(path)
            if stat.S_ISDIR(kind):
                pending.append(path)
                continue
            if (path.suffix != ".py" or path.name in ("__init__.py", "conftest.py")
                    or not matches(path.name, patterns)):
                continue
            if not stat.S_ISREG(kind):
                raise ValueError("Expected a regular test file")
            if "." in path.stem:
                raise ValueError(f"Dotted test filename: {path.name}")
            ancestors = []
            for parent in path.parents:
                if not package(parent):
                    break
                ancestors.append(parent)
            parts = []
            for folder in reversed(ancestors):
                parts.append(folder.name)
                packages[".".join(parts)].add(label(folder))
            key = ".".join([*parts, path.stem])
            modules[key].append(label(path))

    findings = []
    for name in sorted(set(modules) | set(packages)):
        sources = sorted(modules.get(name, []))
        folders = sorted(packages.get(name, set()))
        if len(sources) + len(folders) > 1:
            findings.append(dict(name=name, files=sources, packages=folders))
    report = dict(files=sum(map(len, modules.values())),
                modules={k: sorted(modules[k]) for k in sorted(modules)},
                conflicts=findings)
    if selection:
        report.update(testpaths=selection, fallback=not starts,
                      unmatched=sorted(key for key, paths in selection.items() if not paths))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("root", type=Path)
    parser.add_argument("--pattern", action="append", help="replace test filename globs, repeatable")
    parser.add_argument("--exclude", action="append", default=[], help="skip basename glob, repeatable")
    parser.add_argument("--json", action="store_true", help="include full module map")
    parser.add_argument("--testpath", action="append", default=[],
                        help="directory glob relative to root, repeat for each testpaths entry")
    args = parser.parse_args(argv)
    try:
        report = analyze(args.root, args.pattern or PATTERNS, args.exclude, args.testpath)
    except (ValueError, OSError, RuntimeError) as exc:
        print("Cannot inspect tree:", ascii(str(exc)), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for spec in report.get("unmatched", []):
            print("Unmatched testpath", ascii(spec))
        if report.get("fallback"):
            print("All patterns missed. Showing root discovery.")
        for item in report["conflicts"]:
            print("Conflicting name", ascii(item["name"]))
            for key in ("files", "packages"):
                for path in item[key]:
                    print(" ", key, ascii(path))
        print(report["files"], "test files,", len(report["conflicts"]), "conflicting names")
    return int(bool(report["conflicts"] or report.get("unmatched")))


if __name__ == "__main__":
    sys.exit(main())
