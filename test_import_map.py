"""Map possible pytest prepend/append import collisions without importing tests."""
import argparse
import configparser
import shlex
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


PYTEST_DIRS = tuple(x for x in EXCLUDE if x not in ("env", "__pycache__"))


def environment(folder):
    def has(name, check):
        try:
            return check(mode(folder / name))
        except FileNotFoundError:
            return False

    return (has("pyvenv.cfg", stat.S_ISREG) or
            (has("conda-meta", stat.S_ISDIR) and has("conda-meta/history", stat.S_ISREG)))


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


def analyze(root, patterns=PATTERNS, exclude=(), testpaths=(), norecurse=None):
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
    skip = (*EXCLUDE, *exclude) if norecurse is None else ("__pycache__", *exclude)
    pending = sorted(starts or {root})
    visited = set()
    while pending:
        folder = pending.pop()
        if folder in visited:
            continue
        visited.add(folder)
        for path in folder.iterdir():
            if matches(path.name, skip):
                continue
            kind = mode(path)
            if stat.S_ISDIR(kind):
                if norecurse is not None and (matches(path.name, norecurse) or environment(path)):
                    continue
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


def read_config(path):
    if not stat.S_ISREG(mode(path)):
        raise ValueError
    native = False
    if path.suffix == ".ini":
        cfg = configparser.ConfigParser(interpolation=None, delimiters=("=",))
        cfg.optionxform = str
        cfg.read_string(path.read_text(encoding="utf-8-sig"))
        if cfg.defaults() or not cfg.has_section("pytest"):
            raise ValueError
        table = cfg["pytest"]
    elif path.suffix == ".toml":
        import tomllib
        with path.open("rb") as stream:
            doc = tomllib.load(stream)
        if "pytest" in doc and "pytest" in doc.get("tool", {}):
            raise ValueError
        if "pytest" in doc:
            table = doc["pytest"]
            native = True
        else:
            table = doc["tool"]["pytest"]
            if "ini_options" in table:
                if len(table) != 1:
                    raise ValueError
                table = table["ini_options"]
            else:
                native = True
    else:
        raise ValueError
    if not isinstance(table, (dict, configparser.SectionProxy)):
        raise ValueError

    def strings(key, default):
        if key not in table:
            return default
        value = table[key]
        if isinstance(value, str) and not native:
            value = shlex.split(value)
        if not isinstance(value, list) or not all(isinstance(x, str) and x for x in value):
            raise ValueError
        return value

    patterns = strings("python_files", PATTERNS)
    dirs = strings("norecursedirs", PYTEST_DIRS)
    if any("/" in pat or "\\" in pat for pat in (*patterns, *dirs)):
        raise ValueError
    return patterns, strings("testpaths", ()), dirs


def compare_configs(root, paths, exclude):
    reports = {}
    sets = []
    for key, path in zip(("before", "after"), paths):
        try:
            patterns, selection, dirs = read_config(path)
        except ImportError:
            raise ValueError("TOML comparison requires Python 3.11+") from None
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError,
                configparser.Error):
            raise ValueError(f"Invalid or unsupported {key} configuration") from None
        report = analyze(root, patterns, exclude, selection, dirs)
        report["norecursedirs"] = list(dirs)
        sets.append({name for group in report.pop("modules").values() for name in group})
        reports[key] = report
    reports["added"] = sorted(sets[1] - sets[0])
    reports["removed"] = sorted(sets[0] - sets[1])
    return reports


def show(report):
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


def flagged(report):
    return bool(report["conflicts"] or report.get("unmatched"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("root", type=Path)
    parser.add_argument("--pattern", action="append", help="replace test filename globs, repeatable")
    parser.add_argument("--exclude", action="append", default=[], help="skip basename glob, repeatable")
    parser.add_argument("--json", action="store_true", help="include full module map")
    parser.add_argument("--testpath", action="append", default=[],
                        help="directory glob relative to root, repeat for each testpaths entry")
    parser.add_argument("--compare-config", nargs=2, type=Path, metavar=("BEFORE", "AFTER"))
    args = parser.parse_args(argv)
    if args.compare_config and (args.pattern or args.testpath):
        parser.error("config comparison supplies its own patterns and testpaths")
    try:
        if args.compare_config:
            report = compare_configs(args.root, args.compare_config, args.exclude)
        else:
            report = analyze(args.root, args.pattern or PATTERNS, args.exclude, args.testpath)
    except (ValueError, OSError, RuntimeError) as exc:
        print("Cannot inspect tree:", ascii(str(exc)), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2))
    elif args.compare_config:
        for key in ("before", "after"):
            print(key)
            print("norecursedirs", ascii(report[key]["norecursedirs"]))
            show(report[key])
        for key in ("added", "removed"):
            for name in report[key]:
                print(key, ascii(name))
    else:
        show(report)
    if args.compare_config:
        return int(bool(report["added"] or report["removed"]) or
                   any(flagged(report[key]) for key in ("before", "after")))
    return int(flagged(report))



if __name__ == "__main__":
    sys.exit(main())
