# Design and acceptance

User: someone checking a pair of offline Maildir exports after copying or migration.
Workflow: create quiescent snapshots → compare → inspect missing/extra copy totals
and capped hashes → optionally request private relative paths to locate differences.

Each committed message path is a copy, including multiple paths to one inode. The
content key is SHA-256 of exact bytes. A temporary SQLite table has a primary key
of side/folder/digest and an incrementing copy count. Grouping the two sides yields
missing/extra multiplicities without storing every message in memory. Tree mode
uses an empty folder key. Example paths are retained only in the local temporary
index and are included in output only on explicit request.

Filesystem traversal rejects observed links and reparse points, partial Maildirs,
nonregular message files and excessive depth/entries. Pre/open/post file metadata
and pre/post directory metadata are compared. This catches observed changes but
cannot replace atomic snapshots; concurrent writers are outside the supported scope.
Cross-API comparisons use identity, size and mtime; ctime is compared only within
the same API because of [CPython #157671](https://github.com/python/cpython/issues/157671).
Message content is never parsed, normalized or written. tmp and metadata exclusions
are counted rather than silently treated as committed messages.

Acceptance: renamed files compare equal; duplicate loss and changed bodies with
the same Message-ID fail; folder moves fail in folder mode and pass in tree mode;
independent Counter arithmetic matches missing/extra totals; sample caps retain
full totals; errors and resource limits return incomplete results; reports contain
no headers, bodies or paths by default; source bytes remain unchanged; installed
wheel demo runs from outside the repository. CI covers Linux/Windows and Python
3.11/3.13/3.14. Symbolic-link tests skip only where OS permissions prevent creating
a fixture and report that skip explicitly.
