# maildir-tally

Compare two offline Maildir snapshots by **message bytes and duplicate count**.
Verify that a copy or migration preserved the expected message content even when
filenames, delivery state and message IDs are misleading.

[中文说明](README.zh-CN.md) · [Design and acceptance](DESIGN.md)

For example, two identical copies on the left and one on the right are a missing
copy. A Message-ID set comparison would miss it. A changed body with the same
Message-ID is also different here. The tool reads files in chunks, stores SHA-256
multisets in a temporary SQLite index, and does not parse or print email headers.

## Install

Python 3.11+; no runtime third-party dependencies, network or mail server needed:

```sh
git clone https://github.com/KanadeK/maildir-tally.git
cd maildir-tally
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install .
```

Alternatively download the wheel from [Releases](https://github.com/KanadeK/maildir-tally/releases)
and install it with `python -m pip install path/to/maildir_tally-0.1.0-py3-none-any.whl`.
The package is not published on PyPI.

## Compare snapshots

Stop delivery/synchronization or make filesystem snapshots first. Each root must
be a Maildir with `cur/` and `new/` directories. Nested Maildir++ folders such as
`.Archive/` and hierarchical mailbox directories are discovered recursively.

```sh
maildir-tally ./before ./after
maildir-tally ./before ./after --json > report.json
```

Default `--scope folder` requires each folder's byte-content multiset to match;
renaming a message or moving it from `new/` to `cur/` is fine. Moving messages
between folders produces differences. For an intentional folder reorganization:

```sh
maildir-tally ./before ./after --scope tree --json
```

Tree scope ignores folder membership while retaining duplicate multiplicity across
the whole tree. It therefore cannot validate a folder migration's organization.
Line endings, headers and all other message bytes remain significant in both modes.
No message normalization, decoding, rewriting, deletion or synchronization occurs.

Exit codes: **0** complete scan with equal multisets; **1** complete scan with
differences; **2** incomplete/invalid scan. An error never returns partial equality.
An empty valid Maildir can compare equal; JSON marks `empty_left` for visibility.

## Reports and privacy

JSON schema version 1 contains per-side message/byte/mailbox counts, missing and
extra copies, differing groups, capped examples, and `complete`/`passed` flags.
Up to 20 differing groups are shown by default; totals always cover the entire scan.
`--max-samples 0` suppresses group samples. `samples_truncated` is explicit.

Default samples contain content hashes, copy counts and hashed folder identifiers.
They contain **no message IDs, subjects, addresses, body text, input root paths or
message filenames**. Hashes are fingerprints, not anonymization: someone who knows
a candidate message can compute its hash and test membership. Keep receipts private.

Use `--show-paths --json` only when you want actual relative folder names and one
example path per side/group to locate differences. These paths can contain private
information. No email header or body is included even in this mode.

`tmp/` delivery entries are excluded and counted without reading their contents.
Ordinary files outside `cur/` and `new/` are counted as metadata and excluded.
A partial mailbox with just one of `cur/` or `new/`, nonregular message entries,
observed symlinks/reparse points, inaccessible files or observed changes fail closed.
Hardlinks at different message paths count as separate copies.

## Reproducible example

From the clone with the package installed:

```sh
python examples/demo.py
```

The demo builds temporary synthetic Maildirs, invokes the installed CLI, proves
that one lost duplicate fails, restores it under a different filename and proves
equality. It also asserts that message header values do not appear in JSON.

```text
One duplicate lost: exit=1, missing_copies=1
Both copies present with new filenames: exit=0
```

## Bounds and limits

Defaults, applied separately to each side:

| Option | Default | Meaning |
|---|---:|---|
| `--max-messages` | 1,000,000 | committed message files |
| `--max-total-bytes` | 68,719,476,736 | 64 GiB of message bytes |
| `--max-message-bytes` | 268,435,456 | 256 MiB per message |
| `--max-entries` | 2,000,000 | visited directory entries, including metadata/tmp |
| `--max-samples` | 20 | reported differences; allowed range 0–1,000 |

Message reads use at most 1 MiB chunks. The SQLite index uses disk space proportional
to distinct folder/content groups; a 2 MiB page cache is requested. Directory depth
is limited to 64. Insufficient scratch space or reaching any limit is an incomplete
scan, not a pass. Temporary index files are removed on normal completion/errors;
an OS kill can leave a `maildir-tally-*` directory in your OS temporary directory.
It contains hashes and relative example paths; remove that specific leftover if needed.

v0.1.0 supports filesystem Maildir content only. It does not compare IMAP flags,
dates, permissions, UID mappings or Dovecot indexes; it does not understand mbox or
encrypted mail stores. Both sides must use matching folder layouts in folder mode.
Filenames must be UTF-8 representable. It detects observed metadata changes but
does not provide an atomic snapshot or protection against a malicious concurrent
filesystem writer. Use stable, trusted snapshots. Read-only opens can update OS
access times. Byte equality is SHA-256 based, not an independent cryptographic audit.

## Why another comparison tool?

[maildirdiff](https://github.com/xai/maildirdiff) is useful for metadata-oriented
message inspection. [doveadm sync](https://doc.dovecot.org/main/core/man/doveadm-sync.1.html)
is a mature synchronization system. This tool instead answers a narrower question:
did these offline snapshots retain the same bytes **and number of copies**, with
content-free reports and no server configuration? It never repairs the result.

## Development and cleanup

```sh
python -m pip install -e . ruff==0.14.2 build==1.3.0
python -m unittest discover -s tests -v
ruff check .
ruff format --check .
python -m build
```

Uninstall with `python -m pip uninstall maildir-tally`. The tool keeps no persistent
state; delete redirected reports yourself. The demo automatically removes its
synthetic messages. The package and fixtures are original, MIT licensed and use
Python's standard library; dev tools/CI actions retain their own upstream licenses.
See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
