"""Read-only byte-content multisets for quiescent Maildir snapshots."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import stat
import tempfile
from pathlib import Path


class ScanError(ValueError):
    """A scan is incomplete; fixed codes never contain user data."""


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _content_stamp(info):
    # Windows path stat and fstat can give ctime different meanings (CPython #157671).
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _safe_info(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ScanError("link_or_reparse_point")
    return info


def _hash_message(path, max_message_bytes, remaining_bytes):
    before = _safe_info(path)
    if not stat.S_ISREG(before.st_mode):
        raise ScanError("non_regular_message")
    if before.st_size > max_message_bytes or before.st_size > remaining_bytes:
        raise ScanError("byte_limit")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as source:
        opened = os.fstat(source.fileno())
        if _content_stamp(opened) != _content_stamp(before):
            raise ScanError("snapshot_changed")
        digest = hashlib.sha256()
        count = 0
        while chunk := source.read(min(1048576, max_message_bytes - count + 1)):
            count += len(chunk)
            if count > max_message_bytes or count > remaining_bytes:
                raise ScanError("byte_limit")
            digest.update(chunk)
        if count != before.st_size or _stamp(os.fstat(source.fileno())) != _stamp(opened):
            raise ScanError("snapshot_changed")
    if _stamp(_safe_info(path)) != _stamp(before):
        raise ScanError("snapshot_changed")
    return digest.hexdigest(), count


def _scan(
    root, side, connection, *, scope, max_messages, max_total_bytes, max_message_bytes, max_entries
):
    root = Path(root).absolute()
    if not stat.S_ISDIR(_safe_info(root).st_mode):
        raise ScanError("invalid_root")
    totals = {
        "messages": 0,
        "bytes": 0,
        "mailboxes": 0,
        "tmp_entries": 0,
        "metadata_files": 0,
        "entries_scanned": 0,
    }

    def entry_seen():
        totals["entries_scanned"] += 1
        if totals["entries_scanned"] > max_entries:
            raise ScanError("entry_limit")

    def scan_bucket(bucket, folder):
        initial = _safe_info(bucket)
        if not stat.S_ISDIR(initial.st_mode):
            raise ScanError("invalid_maildir")
        with os.scandir(bucket) as entries:
            for entry in entries:
                entry_seen()
                if totals["messages"] >= max_messages:
                    raise ScanError("message_limit")
                path = bucket / entry.name
                digest, size = _hash_message(
                    path, max_message_bytes, max_total_bytes - totals["bytes"]
                )
                group = folder if scope == "folder" else ""
                relative = path.relative_to(root).as_posix()
                try:
                    relative.encode("utf-8")
                except UnicodeError as error:
                    raise ScanError("unsupported_filename") from error
                connection.execute(
                    "INSERT INTO counts(side, folder, digest, copies, example) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(side, folder, digest) DO UPDATE SET copies=copies+1",
                    (side, group, digest, 1, relative),
                )
                totals["messages"] += 1
                totals["bytes"] += size
        if _stamp(_safe_info(bucket)) != _stamp(initial):
            raise ScanError("snapshot_changed")

    def walk(directory, depth=0):
        if depth > 64:
            raise ScanError("directory_depth_limit")
        initial = _safe_info(directory)
        if not stat.S_ISDIR(initial.st_mode):
            raise ScanError("invalid_directory")
        cur = directory / "cur"
        new = directory / "new"
        has_cur = os.path.lexists(cur)
        has_new = os.path.lexists(new)
        if has_cur != has_new or (directory == root and not has_cur):
            raise ScanError("invalid_maildir")
        if has_cur:
            totals["mailboxes"] += 1
            folder = directory.relative_to(root).as_posix()
            scan_bucket(cur, folder)
            scan_bucket(new, folder)
        with os.scandir(directory) as entries:
            for entry in entries:
                entry_seen()
                path = directory / entry.name
                info = _safe_info(path)
                if entry.name in {"cur", "new"} and has_cur:
                    continue
                if entry.name == "tmp" and has_cur:
                    if not stat.S_ISDIR(info.st_mode):
                        raise ScanError("invalid_maildir")
                    with os.scandir(path) as temporary:
                        for _ in temporary:
                            entry_seen()
                            totals["tmp_entries"] += 1
                    continue
                if stat.S_ISDIR(info.st_mode):
                    walk(path, depth + 1)
                elif stat.S_ISREG(info.st_mode):
                    totals["metadata_files"] += 1
                else:
                    raise ScanError("non_regular_entry")
        if _stamp(_safe_info(directory)) != _stamp(initial):
            raise ScanError("snapshot_changed")

    walk(root)
    connection.commit()
    return totals


def compare(
    left: Path,
    right: Path,
    *,
    scope: str = "folder",
    max_samples: int = 20,
    max_messages: int = 1000000,
    max_total_bytes: int = 68719476736,
    max_message_bytes: int = 268435456,
    max_entries: int = 2000000,
    show_paths: bool = False,
) -> dict:
    """Compare bytes and duplicate multiplicity; no email headers are parsed.

    Limits apply to each side separately. A scan error raises rather than
    returning a partial result that could be mistaken for equality.
    """
    if scope not in {"folder", "tree"}:
        raise ScanError("invalid_scope")
    if (
        not 0 <= max_samples <= 1000
        or min(max_messages, max_total_bytes, max_message_bytes, max_entries) < 1
    ):
        raise ScanError("invalid_limit")
    with tempfile.TemporaryDirectory(prefix="maildir-tally-") as directory:
        connection = sqlite3.connect(Path(directory) / "counts.sqlite3")
        try:
            connection.execute("PRAGMA temp_store=FILE")
            connection.execute("PRAGMA cache_size=-2048")
            connection.execute(
                "CREATE TABLE counts(side INTEGER, folder TEXT, digest TEXT, copies INTEGER, "
                "example TEXT, PRIMARY KEY(side,folder,digest)) WITHOUT ROWID"
            )
            options = dict(
                scope=scope,
                max_messages=max_messages,
                max_total_bytes=max_total_bytes,
                max_message_bytes=max_message_bytes,
                max_entries=max_entries,
            )
            left_totals = _scan(left, 0, connection, **options)
            right_totals = _scan(right, 1, connection, **options)
            missing = extra = groups = 0
            samples = []
            rows = connection.execute(
                "SELECT folder, digest, "
                "SUM(CASE WHEN side=0 THEN copies ELSE 0 END) AS l, "
                "SUM(CASE WHEN side=1 THEN copies ELSE 0 END) AS r, "
                "MAX(CASE WHEN side=0 THEN example END), "
                "MAX(CASE WHEN side=1 THEN example END) "
                "FROM counts GROUP BY folder,digest HAVING l != r ORDER BY folder,digest"
            )
            for folder, digest, lcount, rcount, lpath, rpath in rows:
                groups += 1
                missing += max(0, lcount - rcount)
                extra += max(0, rcount - lcount)
                if len(samples) < max_samples:
                    item = {"sha256": digest, "left_copies": lcount, "right_copies": rcount}
                    if scope == "folder":
                        item["folder_id"] = hashlib.sha256(folder.encode("utf-8")).hexdigest()
                    if show_paths:
                        item.update(folder=folder, left_example=lpath, right_example=rpath)
                    samples.append(item)
        finally:
            connection.close()
    return {
        "schema_version": 1,
        "scope": scope,
        "passed": groups == 0,
        "complete": True,
        "left": left_totals,
        "right": right_totals,
        "missing_copies": missing,
        "extra_copies": extra,
        "differing_groups": groups,
        "samples": samples,
        "samples_truncated": groups > len(samples),
        "paths_included": show_paths,
        "empty_left": left_totals["messages"] == 0,
    }
