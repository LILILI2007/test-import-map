# Test Import Map

Find competing Python import names before pytest collects a test tree.
Inspect filenames and package markers without loading conftest, importing
tests, reading file contents or installing pytest. See [pytest issue 3151](https://github.com/pytest-dev/pytest/issues/3151)
and the [pytest import guide](https://docs.pytest.org/en/stable/explanation/pythonpath.html).

## Run

Download and extract the [latest release](https://github.com/LILILI2007/test-import-map/releases/latest).
Use Python 3.9+ with no third-party packages. Copy test_import_map.py anywhere.

```sh
python -I -S test_import_map.py ./tests
python -I -S test_import_map.py . --exclude generated --json
python -I -S test_import_map.py . --pattern 'spec_*.py' --pattern '*_test.py'
```

The root must be a directory. Exit 0 means no competing names among the
selected files, including an empty selection. Exit 1 means review unmatched testpaths or the listed
names. Exit 2 means input or inspection failure. JSON includes the file count,
full module map and conflicts. Human output lists conflicting names only
and a summary. Review filenames before sharing.

## Read the report

For this tree, both test filenames are unique

```text
service_a/localtests/__init__.py
service_a/localtests/test_login.py
service_b/localtests/__init__.py
service_b/localtests/test_cart.py
```

Running from the parent with root . reports

```text
Conflicting name 'localtests'
  packages 'service_a/localtests'
  packages 'service_b/localtests'
2 test files, 1 conflicting names
```

The first localtests package imported can hide the second. Give packages
distinct qualified names or collect the services separately. For duplicate
standalone tests, rename the files or use distinct regular packages.
A test module and package sharing a name can also compete.
Verify changes with pytest --collect-only on trusted code. Collection executes
project code. Changing to importlib mode has different import semantics.

## Check directory testpaths before collection

Copy each directory entry from your pytest testpaths setting into a separate
--testpath option. The tool does not read configuration automatically.
Quote globs to prevent expansion by your shell.

```sh
python -I -S test_import_map.py . --testpath 'services/*/tests' --testpath integration --json
```

This models launching pytest at its project root without positional targets
or --pyargs. If every pattern misses, pytest can search the current directory
instead. The report then shows the wider map and sets fallback to true.
An existing empty directory counts as a match. Review unmatched entries
even if another pattern matched. Any unmatched entry causes exit 1.
The testpaths map lists each pattern's matches. Overlapping directories
count once. See [pytest issue 11013](https://github.com/pytest-dev/pytest/issues/11013).

Use relative, case-sensitive directory globs with forward slashes.
A complete `**` component matches zero or more directory levels before
another component. Wildcards omit dot-prefixed directories unless the
component starts with a dot. Pattern expansion precedes basename exclusions.
Recursive expansion may visit large trees. Parent traversal, terminal `**`,
file matches and absolute paths are unsupported. Filesystem casing can
differ from pytest on Windows. An empty selection with no unmatched entries
is still a successful map, even though pytest may exit 5.


## Preview a configuration migration

```sh
python -I -S test_import_map.py . --compare-config pytest.ini pyproject.toml --json
```

Select two trusted configurations explicitly. Both are modeled at the same
scan root, regardless of file location. The before and after objects include
file counts and conflicts. The added and removed arrays contain relative
candidate paths. Exit 1 includes any file set change, conflict or unmatched
testpath on either side. This can reveal changes even when counts are equal.
See [pytest issue 13330](https://github.com/pytest-dev/pytest/issues/13330).

The tool compares testpaths, python_files and norecursedirs.
In comparison mode, norecursedirs replaces the pytest 9.2 default list.
For example, setting it to just generated can expose nested build, dist,
hidden and node_modules directories. Both reports show the effective list.
Use basename globs only. Patterns apply to child directories, leaving
explicit starting directories and matching file names alone. An empty
list clears the patterns. The scanner still skips __pycache__ and child
environments marked by pyvenv.cfg or conda-meta/history. A plain env
directory participates. See [pytest issue 1982](https://github.com/pytest-dev/pytest/issues/1982).

Use simple space-separated values in .ini [pytest] sections.
With Python 3.11+ use arrays in .toml [pytest], [tool.pytest] or
[tool.pytest.ini_options] sections. A recognizable section is required.
Use basename patterns for python_files, directory patterns for testpaths,
and forward slashes. INI parsing uses configparser and shlex. Avoid inline
comments, plugin syntax and unusual escaping. Repeat --exclude to apply
the same additional exclusions to both maps.

This does not determine which configuration pytest selects. It ignores
addopts, plugins and other settings. Candidate files can
contain no tests. Verify actual collection on trusted projects using
pytest --collect-only -c followed by each config filename.


## Model and limits

* Models prepend and append with default regular package discovery.
  For each test file, consecutive identifier-named parent folders containing
  __init__.py supply the package prefix, including ancestors above the scan
  root. Paths are relative to the supplied root.
* Default case-sensitive filename globs are test_*.py and *_test.py.
  Repeated --pattern replaces the defaults. Only .py files participate.
  Excludes conftest.py and __init__.py. Dotted test stems are rejected.
* Outside comparison mode, basename exclusions apply below the root to files and folders.
  Defaults are .*, __pycache__, build, dist, node_modules, venv, env, CVS,
  _darcs, *.egg and {arch}. Repeat --exclude to add patterns.
* Use stable local trees. Encountered links and Windows reparse points
  stop inspection. Distinct paths to the same hard-linked file can be flagged.
  No automatic config discovery, installed modules, sys.path order, custom collection,
  namespace discovery or importlib mode simulation. Only packages containing
  selected tests participate. A report predicts possible conflicts.
* Tested on Windows against pytest 9.2.0 using both prepend and append.
  Run the standalone unit suite with `python -m unittest -q`.

MIT license.
