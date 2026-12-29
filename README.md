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
selected files, including an empty selection. Exit 1 means review the listed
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

## Model and limits

* Models prepend and append with default regular package discovery.
  For each test file, consecutive identifier-named parent folders containing
  __init__.py supply the package prefix, including ancestors above the scan
  root. Paths are relative to the supplied root.
* Default case-sensitive filename globs are test_*.py and *_test.py.
  Repeated --pattern replaces the defaults. Only .py files participate.
  Excludes conftest.py and __init__.py. Dotted test stems are rejected.
* Basename exclusions apply below the root to files and folders.
  Defaults are .*, __pycache__, build, dist, node_modules, venv, env, CVS,
  _darcs, *.egg and {arch}. Repeat --exclude to add patterns.
* Use stable local trees. Encountered links and Windows reparse points
  stop inspection. Distinct paths to the same hard-linked file can be flagged.
  No pytest configuration, installed modules, sys.path order, custom collection,
  namespace discovery or importlib mode simulation. Only packages containing
  selected tests participate. A report predicts possible conflicts.
* Tested on Windows against pytest 9.2.0 using both prepend and append.
  Run the standalone unit suite with `python -m unittest -q`.

MIT license.
