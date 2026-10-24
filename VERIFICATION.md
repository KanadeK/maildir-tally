# v0.1.0 verification

Local validation on Windows / Python 3.13.16, 2026-10-24:

- `python -m unittest discover -s tests -v`: 17 tests run, 16 passed, 1 skipped
  because the local Windows account could not create a symbolic-link fixture.
  The CI Linux jobs exercise that test without this permission requirement.
- Passing and deliberately failing installed-CLI demo: duplicate loss exits 1;
  restoring the second copy under another filename exits 0.
- Ruff 0.14.2 lint and format checks passed. Wheel and source archive built;
  wheel installed without dependencies into a new virtual environment and its
  real demonstration invoked from a directory outside the checkout.
- Manual review covered byte-preserving reads, multiset arithmetic, parameterized
  SQLite writes, temporary-index cleanup, capped report samples, resource limits,
  links/reparse checks, incomplete-scan exit codes, report privacy and MIT scope.

An observed Windows stat/fstat ctime mismatch was reproduced and fixed by comparing
cross-API identity/size/mtime and same-API before/after timestamps. A regression
test preserves detection of real file changes. The upstream behavior is documented
in [CPython #157671](https://github.com/python/cpython/issues/157671).

No atomic snapshot, malicious-filesystem isolation, IMAP metadata validation,
cryptographic security audit or macOS test is claimed. See README limitations and
the actual six-job GitHub Actions results for cross-platform verification.
