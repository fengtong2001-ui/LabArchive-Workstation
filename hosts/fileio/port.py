"""Low-level guarded file port for IO-01 (stdlib only, explicit authorized root).

This module performs no discovery of user documents and never touches paths outside an
explicitly authorized root. It provides:
- path traversal/symlink/out-of-root guards
- read-only snapshots (no backup/temp/private dirs created)
- permission/hardlink/private-backup-dir guards
- same-volume temp + fsync + readback verify + atomic replace helpers
- backup file creation without overwrite and directory fsync
The real global original-write switch stays off at app level (DEMO-01 integration);
IO-01 tests operate only on synthetic copies under temporary roots.
"""
from __future__ import annotations

import hashlib
import os

from .envelope import canonical_json, error_response, ok


class PortError(Exception):
    def __init__(self, code, message, reason=None, details=None, recoverable=False,
                 actions=("none",)):
        super().__init__(message)
        self.code = code
        self.message = message
        self.reason = reason or code
        self.details = dict(details or {})
        self.recoverable = bool(recoverable)
        self.actions = tuple(actions)

    def response(self, trace_id="fileio"):
        return error_response(self.code, self.message, reason=self.reason,
                              details=self.details, recoverable=self.recoverable,
                              actions=self.actions, trace_id=trace_id)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(bytes(data)).hexdigest()


def fsync_dir(path):
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    fd = os.open(str(path), flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_all(fd, data):
    view = memoryview(bytes(data))
    while view:
        n = os.write(fd, view)
        if n <= 0:
            raise OSError("short write")
        view = view[n:]


class GuardedRoot:
    """Explicit authorized root directory with path and filesystem guards."""

    def __init__(self, root, backup_dir_name=".labarchive_backups"):
        self.raw_root = os.fspath(root)
        if os.path.islink(self.raw_root):
            raise PortError("permission_denied", "authorized root must not be a symlink",
                            reason="symlink_not_allowed", details={"path": self.raw_root})
        if not os.path.isdir(self.raw_root):
            raise PortError("not_found", "authorized root directory does not exist",
                            reason="root_not_found", details={"path": self.raw_root})
        self.root_real = os.path.realpath(self.raw_root)
        if self.root_real in ("/", os.path.expanduser("~")):
            raise PortError("permission_denied", "refusing to authorize root or home directory",
                            reason="unsafe_root", details={"path": self.root_real})
        self.root = self.root_real
        self.backup_dir_name = backup_dir_name

    # ---------------- path guards ----------------
    def normalize_rel(self, rel_path):
        if isinstance(rel_path, os.PathLike):
            rel_path = os.fspath(rel_path)
        if not isinstance(rel_path, str) or not rel_path or "\x00" in rel_path:
            raise PortError("invalid_request", "path must be a non-empty string",
                            reason="invalid_path")
        if os.path.isabs(rel_path):
            raise PortError("permission_denied", "absolute paths are not allowed",
                            reason="out_of_root", details={"path": rel_path})
        parts = rel_path.replace("\\", "/").split("/")
        clean = []
        for part in parts:
            if part in ("", "."):
                continue
            if part == "..":
                raise PortError("permission_denied", "path traversal is not allowed",
                                reason="out_of_root", details={"path": rel_path})
            clean.append(part)
        if not clean:
            raise PortError("invalid_request", "empty relative path", reason="invalid_path")
        return "/".join(clean)

    def resolve(self, rel_path, must_exist=True, require_regular=True, allow_dir=False):
        rel = self.normalize_rel(rel_path)
        cur = self.root
        parts = rel.split("/")
        for idx, part in enumerate(parts):
            cur = os.path.join(cur, part)
            if os.path.islink(cur):
                raise PortError("permission_denied",
                                "symlinks are not allowed in guarded file paths",
                                reason="symlink_not_allowed",
                                details={"path": rel, "component": "/".join(parts[:idx + 1])})
            is_last = idx == len(parts) - 1
            if not is_last:
                if not os.path.isdir(cur):
                    if must_exist:
                        raise PortError("not_found", "parent directory missing",
                                        reason="not_found", details={"path": rel})
                    break
            else:
                if os.path.lexists(cur):
                    if require_regular and not allow_dir and not os.path.isfile(cur):
                        raise PortError("permission_denied", "target is not a regular file",
                                        reason="not_regular_file", details={"path": rel})
                    if allow_dir and not os.path.isdir(cur):
                        raise PortError("permission_denied", "target is not a directory",
                                        reason="not_directory", details={"path": rel})
                elif must_exist:
                    raise PortError("not_found", "file not found",
                                    reason="not_found", details={"path": rel})
        full = os.path.join(self.root, *parts)
        real = os.path.realpath(full)
        if real != self.root and not real.startswith(self.root + os.sep):
            raise PortError("permission_denied", "path resolves outside authorized root",
                            reason="out_of_root", details={"path": rel})
        return rel, full

    # ---------------- snapshots (read-only, no side effects) ----------------
    def snapshot(self, rel_path):
        rel, full = self.resolve(rel_path, must_exist=True, require_regular=True)
        return self.snapshot_full(rel, full)

    def snapshot_full(self, rel, full):
        st = os.stat(full, follow_symlinks=False)
        if os.path.islink(full) or not os.path.isfile(full):
            raise PortError("permission_denied", "target is not a regular file",
                            reason="not_regular_file", details={"path": rel})
        with open(full, "rb") as fh:
            data = fh.read()
        digest = sha256_bytes(data)
        return {
            "path": rel, "sha256": digest, "fingerprint": "sha256:" + digest,
            "size": len(data), "mode": st.st_mode & 0o777,
            "modeOctal": format(st.st_mode & 0o777, "04o"),
            "inode": st.st_ino, "device": st.st_dev, "nlink": st.st_nlink,
            "mtimeNs": st.st_mtime_ns,
        }

    def read_bytes(self, rel_path):
        rel, full = self.resolve(rel_path, must_exist=True, require_regular=True)
        snap = self.snapshot_full(rel, full)
        with open(full, "rb") as fh:
            data = fh.read()
        if sha256_bytes(data) != snap["sha256"]:
            raise PortError("validation_failed", "file changed while reading",
                            reason="read_race", details={"path": rel}, recoverable=True,
                            actions=("reload",))
        return snap, data

    # ---------------- write guards ----------------
    @staticmethod
    def _has_owner_write(mode):
        return bool(mode & 0o200)

    @staticmethod
    def _has_owner_exec(mode):
        return bool(mode & 0o100)

    def validate_writable_target(self, rel, full, snap):
        st = os.stat(full, follow_symlinks=False)
        if st.st_nlink > 1:
            raise PortError("permission_denied",
                            "target has multiple hard links; refusing to overwrite in place",
                            reason="hardlink_not_allowed",
                            details={"path": rel, "nlink": st.st_nlink})
        if not self._has_owner_write(st.st_mode) or not os.access(full, os.W_OK):
            raise PortError("permission_denied", "target file is not writable",
                            reason="target_not_writable",
                            details={"path": rel, "modeOctal": format(st.st_mode & 0o777, "04o")})
        parent = os.path.dirname(full)
        pst = os.stat(parent, follow_symlinks=False)
        if not os.path.isdir(parent) or not self._has_owner_write(pst.st_mode) \
                or not self._has_owner_exec(pst.st_mode) \
                or not os.access(parent, os.W_OK | os.X_OK):
            raise PortError("permission_denied", "target directory is not writable",
                            reason="directory_not_writable",
                            details={"path": rel, "dirModeOctal": format(pst.st_mode & 0o777, "04o")})
        self.validate_backup_dir(parent, rel)

    def backup_dir_for(self, parent_full):
        return os.path.join(parent_full, self.backup_dir_name)

    def validate_backup_dir(self, parent_full, rel):
        bdir = self.backup_dir_for(parent_full)
        if os.path.lexists(bdir):
            if os.path.islink(bdir):
                raise PortError("permission_denied",
                                "backup directory must not be a symlink",
                                reason="backup_dir_symlink",
                                details={"path": rel, "backupDir": self.backup_dir_name})
            if not os.path.isdir(bdir):
                raise PortError("permission_denied", "backup path is not a directory",
                                reason="backup_dir_not_directory",
                                details={"path": rel, "backupDir": self.backup_dir_name})
            st = os.stat(bdir, follow_symlinks=False)
            mode = st.st_mode & 0o777
            if (mode & 0o077) != 0 or st.st_uid != os.getuid():
                raise PortError("permission_denied",
                                "backup directory is not a private user directory",
                                reason="backup_dir_not_private",
                                details={"path": rel, "backupDir": self.backup_dir_name,
                                         "modeOctal": format(mode, "04o")})
        return bdir

    def ensure_backup_dir(self, parent_full):
        bdir = self.backup_dir_for(parent_full)
        if not os.path.lexists(bdir):
            os.mkdir(bdir, 0o700)
            os.chmod(bdir, 0o700)
            fsync_dir(parent_full)
        if os.path.islink(bdir) or not os.path.isdir(bdir):
            raise PortError("permission_denied", "backup directory is unsafe",
                            reason="backup_dir_unsafe")
        st = os.stat(bdir, follow_symlinks=False)
        if (st.st_mode & 0o777) != 0o700 or st.st_uid != os.getuid():
            raise PortError("permission_denied", "backup directory is not private 0700",
                            reason="backup_dir_not_private")
        return bdir

    # ---------------- atomic temp / backup / replace ----------------
    def ensure_parent_dir(self, rel, full):
        parent = os.path.dirname(full)
        if os.path.islink(parent) or not os.path.isdir(parent):
            raise PortError("permission_denied", "target parent is not a real directory",
                            reason="symlink_not_allowed", details={"path": rel})
        return parent

    def create_temp_candidate(self, rel, full, data, mode, tx_id, index):
        parent = self.ensure_parent_dir(rel, full)
        base = os.path.basename(full)
        temp_name = f".{base}.labarchive-tmp.{tx_id}.{index}"
        temp = os.path.join(parent, temp_name)
        if os.path.lexists(temp):
            raise PortError("validation_failed", "temp candidate already exists",
                            reason="temp_exists", details={"temp": temp_name})
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            write_all(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.chmod(temp, mode & 0o777)
        with open(temp, "rb") as fh:
            got = sha256_bytes(fh.read())
        expected = sha256_bytes(data)
        if got != expected:
            self.unlink_if_safe(temp)
            raise PortError("validation_failed", "temp candidate readback mismatch",
                            reason="readback_mismatch", details={"path": rel},
                            recoverable=True, actions=("retry",))
        return temp, temp_name

    def replace_temp(self, temp, full, rel):
        if os.path.islink(temp) or os.path.islink(full):
            raise PortError("permission_denied", "symlink refused before atomic replace",
                            reason="symlink_not_allowed", details={"path": rel})
        os.replace(temp, full)
        fsync_dir(os.path.dirname(full))

    def create_backup(self, parent_full, backup_name, data, mode):
        bdir = self.ensure_backup_dir(parent_full)
        path = os.path.join(bdir, backup_name)
        if os.path.lexists(path):
            raise PortError("validation_failed", "backup destination already exists",
                            reason="backup_exists", details={"backup": backup_name})
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            write_all(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.chmod(path, mode & 0o777)
        with open(path, "rb") as fh:
            got = sha256_bytes(fh.read())
        if got != sha256_bytes(data):
            self.unlink_if_safe(path)
            raise PortError("validation_failed", "backup readback mismatch",
                            reason="backup_readback_mismatch", recoverable=True,
                            actions=("retry",))
        fsync_dir(bdir)
        fsync_dir(parent_full)
        return path

    def unlink_if_safe(self, path):
        if path and os.path.lexists(path) and not os.path.islink(path) and os.path.isfile(path):
            try:
                os.unlink(path)
                fsync_dir(os.path.dirname(path))
                return True
            except OSError:
                return False
        return False

    def remove_empty_dir(self, path):
        try:
            if os.path.isdir(path) and not os.path.islink(path) and not os.listdir(path):
                os.rmdir(path)
                fsync_dir(os.path.dirname(path))
                return True
        except OSError:
            pass
        return False
