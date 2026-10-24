# Contributing

Use Python 3.11 or later, a virtual environment, and synthetic fixtures only.

```sh
python -m pip install -e . ruff==0.14.2 build==1.3.0
python -m unittest discover -s tests -v
ruff check .
ruff format --check .
python -m build
```

For a behavior change, include a regression test with an independent expected
result. Include a failing input when fixing an error path. Keep runtime dependencies
empty unless the improvement justifies the cost. Public reports and fixtures must
contain no private data. Run the documented demo from an installed wheel before
proposing a release. Follow the supported scope in README.md.

CI only tests, checks and builds. It never commits to this repository. Maintainers
review external contributions and authorship separately before integrating them.
