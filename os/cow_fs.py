#!/usr/bin/env python3
"""
PostAGI-CoWFS: Snapshot-Isolated MVCC / Copy-on-Write Workspace Filesystem
for a 1 Human + 1 Agent Post-AGI OS.

Mounts two kernel VFS views simultaneously from one daemon:
  - Human View: /workspace              (sees Base(E_k) + Delta_H)
  - Agent View: /var/lib/postagi/mnt/agent -> bwrap bind-mounted at /workspace
                                        (sees Base(E_k) + Delta_A)

Properties:
  1. Lock-free parallel reads against immutable Base(E_k).
  2. Fully isolated parallel writes (Delta_H vs Delta_A, including delete tombstones).
  3. Zero-EBUSY atomic Epoch promotion and millisecond Agent rollback.
  4. Typed 3-way merge (`git merge-file` for text; OCC conflict detection for overlap/binary).
  5. Live I/O telemetry ring buffer exposed over HTTP (127.0.0.1:18081).
"""
from __future__ import annotations

import argparse
import collections
import difflib
import errno
import hashlib
import http.server
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

try:
    from fusepy import FUSE, FuseOSError, Operations
except ImportError:
    from fuse import FUSE, FuseOSError, Operations


def _is_binary(data: bytes) -> bool:
    if not data:
        return False
    if b"\x00" in data[:8192]:
        return True
    try:
        data[:8192].decode("utf-8")
        return False
    except UnicodeDecodeError:
        return True


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


class MVCCStore:
    """Thread-safe MVCC snapshot + delta + 3-way merge coordinator."""

    def __init__(self, store_root: Path) -> None:
        self.root = store_root
        self.epochs_dir = self.root / "epochs"
        self.deltas_dir = self.root / "deltas"
        self.meta_path = self.root / "meta.json"
        self.audit_path = self.root / "audit.jsonl"
        self.lock = threading.RLock()
        self.io_events: collections.deque[dict[str, Any]] = collections.deque(maxlen=300)
        self.io_seq = 0
        self.stats = {
            "human_reads": 0,
            "human_writes": 0,
            "agent_reads": 0,
            "agent_writes": 0,
            "merges": 0,
            "rollbacks": 0,
        }
        self._init_store()

    def _init_store(self) -> None:
        self.epochs_dir.mkdir(parents=True, exist_ok=True)
        for p in ("human", "agent"):
            (self.deltas_dir / p / "files").mkdir(parents=True, exist_ok=True)
            wo = self.deltas_dir / p / "whiteouts.json"
            if not wo.exists():
                wo.write_text("[]", encoding="utf-8")
        if not self.meta_path.exists():
            e0 = self.epochs_dir / "E0"
            e0.mkdir(parents=True, exist_ok=True)
            self._seed_initial_workspace(e0)
            self.epoch = 0
            self._save_meta()
            self._audit("init", "system", {"epoch": "E0"})
        else:
            meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
            self.epoch = int(meta.get("epoch", 0))

    def _seed_initial_workspace(self, e0: Path) -> None:
        (e0 / "trip-plan.md").write_text(
            "# 周五深圳客户拜访与发布计划\n\n"
            "## 一、客户拜访议程（我负责撰写）\n"
            "- 10:00 抵达深圳福田客户总部，开始现场方案演示\n"
            "- [待补充具体演示重点]\n\n"
            "## 二、航班与酒店行程预算（交给 Agent 预订整理）\n"
            "- [待 Agent 查询周五上午抵达深圳的航班与会展中心旁酒店]\n",
            encoding="utf-8",
        )
        (e0 / "travel-policy.md").write_text(
            "# 团队差旅标准\n\n"
            "- 机票：经济舱优先，须保证周五 10:00 前抵达深圳会场\n"
            "- 酒店：深圳福田会展中心周边，单晚预算 <= ¥650\n"
            "- 锁单审批：选妥机酒后需本人输入 4 位企业审批码确认\n",
            encoding="utf-8",
        )
        (e0 / "demo-checklist.md").write_text(
            "# 现场演示检查单\n\n"
            "- 携带私有化部署架构图与报价单\n"
            "- 确认客户测试环境网络白名单\n",
            encoding="utf-8",
        )

    def _save_meta(self) -> None:
        self.meta_path.write_text(
            json.dumps({"epoch": self.epoch, "updated_at": time.time()}, indent=2),
            encoding="utf-8",
        )

    def _audit(self, event: str, principal: str, detail: dict[str, Any]) -> None:
        rec = {
            "ts": round(time.time(), 3),
            "epoch": f"E{self.epoch}",
            "event": event,
            "principal": principal,
            "detail": detail,
        }
        with self.audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def log_io(self, principal: str, op: str, rel: str, layer: str) -> None:
        if not rel or rel.startswith("/.") or "/.git" in rel:
            return
        with self.lock:
            self.io_seq += 1
            if op == "READ":
                self.stats[f"{principal}_reads"] += 1
            elif op in ("WRITE", "CREATE", "UNLINK", "RENAME", "MKDIR"):
                self.stats[f"{principal}_writes"] += 1
            self.io_events.append(
                {
                    "seq": self.io_seq,
                    "ts": round(time.time(), 3),
                    "epoch": f"E{self.epoch}",
                    "principal": principal,
                    "op": op,
                    "path": "/workspace" + (rel if rel.startswith("/") else "/" + rel),
                    "layer": layer,
                }
            )

    @property
    def base_dir(self) -> Path:
        return self.epochs_dir / f"E{self.epoch}"

    def delta_files(self, principal: str) -> Path:
        return self.deltas_dir / principal / "files"

    def _whiteouts_path(self, principal: str) -> Path:
        return self.deltas_dir / principal / "whiteouts.json"

    def get_whiteouts(self, principal: str) -> set[str]:
        p = self._whiteouts_path(principal)
        if not p.exists():
            return set()
        return set(json.loads(p.read_text(encoding="utf-8")))

    def set_whiteouts(self, principal: str, items: set[str]) -> None:
        self._whiteouts_path(principal).write_text(
            json.dumps(sorted(items), indent=2), encoding="utf-8"
        )

    @staticmethod
    def norm(rel: str) -> str:
        rel = "/" + rel.lstrip("/")
        if rel != "/" and rel.endswith("/"):
            rel = rel.rstrip("/")
        return rel

    def is_whited_out(self, principal: str, rel: str) -> bool:
        rel = self.norm(rel)
        if rel == "/":
            return False
        wos = self.get_whiteouts(principal)
        cur = rel
        while cur and cur != "/":
            if cur in wos:
                return True
            cur = os.path.dirname(cur)
        return False

    def clear_whiteout_for(self, principal: str, rel: str) -> None:
        rel = self.norm(rel)
        wos = self.get_whiteouts(principal)
        changed = False
        cur = rel
        while cur and cur != "/":
            if cur in wos:
                wos.remove(cur)
                changed = True
            cur = os.path.dirname(cur)
        if changed:
            self.set_whiteouts(principal, wos)

    def add_whiteout(self, principal: str, rel: str) -> None:
        rel = self.norm(rel)
        wos = self.get_whiteouts(principal)
        wos.add(rel)
        self.set_whiteouts(principal, wos)

    def resolve_read(self, principal: str, rel: str) -> tuple[Path | None, str]:
        """Resolve a path for reading in `principal`'s view. Returns (host_path, layer_name)."""
        rel = self.norm(rel)
        with self.lock:
            if rel == "/":
                return self.base_dir, f"Base(E{self.epoch})"
            sub = rel.lstrip("/")
            dpath = self.delta_files(principal) / sub
            if dpath.exists() or dpath.is_symlink():
                tag = "Δ_H" if principal == "human" else "Δ_A"
                return dpath, tag
            if self.is_whited_out(principal, rel):
                return None, "WHITEOUT"
            bpath = self.base_dir / sub
            if bpath.exists() or bpath.is_symlink():
                return bpath, f"Base(E{self.epoch})"
            return None, "NONE"

    def ensure_copy_up(self, principal: str, rel: str) -> Path:
        """Copy-on-write a file or directory from Base(E_k) into principal's delta layer."""
        rel = self.norm(rel)
        with self.lock:
            sub = rel.lstrip("/")
            dpath = self.delta_files(principal) / sub
            dpath.parent.mkdir(parents=True, exist_ok=True)
            self.clear_whiteout_for(principal, rel)
            if dpath.exists() or dpath.is_symlink():
                return dpath
            bpath = self.base_dir / sub
            if bpath.exists():
                if bpath.is_dir():
                    dpath.mkdir(parents=True, exist_ok=True)
                else:
                    shutil.copy2(bpath, dpath)
            return dpath

    def list_dir(self, principal: str, rel: str) -> list[str]:
        rel = self.norm(rel)
        with self.lock:
            if self.is_whited_out(principal, rel) and not (
                self.delta_files(principal) / rel.lstrip("/")
            ).exists():
                raise FuseOSError(errno.ENOENT)
            sub = rel.lstrip("/")
            entries: set[str] = set()
            bdir = self.base_dir / sub if sub else self.base_dir
            ddir = self.delta_files(principal) / sub if sub else self.delta_files(principal)
            if not bdir.is_dir() and not ddir.is_dir():
                raise FuseOSError(errno.ENOENT)
            if bdir.is_dir() and not self.is_whited_out(principal, rel):
                for name in os.listdir(bdir):
                    child = self.norm(os.path.join(rel, name))
                    if not self.is_whited_out(principal, child):
                        entries.add(name)
            if ddir.is_dir():
                for name in os.listdir(ddir):
                    entries.add(name)
            return sorted(entries)

    def _collect_all_files(self, root: Path) -> set[str]:
        out: set[str] = set()
        if not root.exists():
            return out
        for dirpath, _, filenames in os.walk(root):
            for fn in filenames:
                full = Path(dirpath) / fn
                rel = "/" + str(full.relative_to(root))
                out.add(rel)
        return out

    def _effective_state(self, principal: str, rel: str) -> tuple[str, bytes | None]:
        """Return ('present', bytes) or ('deleted', None) for `rel` in principal's view."""
        sub = rel.lstrip("/")
        dpath = self.delta_files(principal) / sub
        if dpath.is_file():
            return "present", dpath.read_bytes()
        if self.is_whited_out(principal, rel):
            return "deleted", None
        bpath = self.base_dir / sub
        if bpath.is_file():
            return "present", bpath.read_bytes()
        return "deleted", None

    def _delta_touched_paths(self, principal: str) -> set[str]:
        paths = self._collect_all_files(self.delta_files(principal))
        wos = self.get_whiteouts(principal)
        base_files = self._collect_all_files(self.base_dir)
        for wo in wos:
            if wo in base_files:
                paths.add(wo)
            prefix = wo.rstrip("/") + "/"
            for bf in base_files:
                if bf.startswith(prefix):
                    paths.add(bf)
        return paths

    def _three_way_merge(self, base_b: bytes, human_b: bytes, agent_b: bytes) -> tuple[bool, bytes]:
        """Run git merge-file on text blobs. Returns (clean_ok, merged_bytes)."""
        if _is_binary(base_b) or _is_binary(human_b) or _is_binary(agent_b):
            return False, human_b
        with tempfile.TemporaryDirectory() as td:
            p_base = Path(td) / "base"
            p_human = Path(td) / "human"
            p_agent = Path(td) / "agent"
            p_base.write_bytes(base_b)
            p_human.write_bytes(human_b)
            p_agent.write_bytes(agent_b)
            proc = subprocess.run(
                [
                    "git",
                    "merge-file",
                    "-p",
                    "-L",
                    "Human (Δ_H)",
                    "-L",
                    f"Base (E{self.epoch})",
                    "-L",
                    "Agent (Δ_A)",
                    str(p_human),
                    str(p_base),
                    str(p_agent),
                ],
                capture_output=True,
                check=False,
            )
            return proc.returncode == 0, proc.stdout

    def inspect_changes(self) -> dict[str, Any]:
        with self.lock:
            h_touched = self._delta_touched_paths("human")
            a_touched = self._delta_touched_paths("agent")
            all_paths = sorted(h_touched | a_touched)
            files: list[dict[str, Any]] = []
            for rel in all_paths:
                sub = rel.lstrip("/")
                bpath = self.base_dir / sub
                base_exists = bpath.is_file()
                base_b = bpath.read_bytes() if base_exists else b""
                h_state, h_b = self._effective_state("human", rel)
                a_state, a_b = self._effective_state("agent", rel)
                h_changed = (h_state == "deleted" and base_exists) or (
                    h_state == "present" and (not base_exists or h_b != base_b)
                )
                a_changed = (a_state == "deleted" and base_exists) or (
                    a_state == "present" and (not base_exists or a_b != base_b)
                )
                if not h_changed and not a_changed:
                    continue

                if h_changed and not a_changed:
                    status = "human_only"
                    clean = True
                elif a_changed and not h_changed:
                    status = "agent_only"
                    clean = True
                else:
                    if h_state == a_state and h_b == a_b:
                        status = "both_identical"
                        clean = True
                    elif h_state == "present" and a_state == "present":
                        clean, _ = self._three_way_merge(base_b, h_b or b"", a_b or b"")
                        status = "both_clean_merge" if clean else "conflict"
                    else:
                        status = "conflict"
                        clean = False

                def _diff_text(before: bytes, after: bytes | None, label: str) -> str:
                    if _is_binary(before) or (after is not None and _is_binary(after)):
                        return f"[binary file: base={len(before)}B, {label}={0 if after is None else len(after)}B]"
                    b_lines = before.decode("utf-8", errors="replace").splitlines(keepends=True)
                    a_lines = (
                        []
                        if after is None
                        else after.decode("utf-8", errors="replace").splitlines(keepends=True)
                    )
                    return "".join(
                        difflib.unified_diff(
                            b_lines,
                            a_lines,
                            fromfile=f"Base(E{self.epoch}){rel}",
                            tofile=f"{label}{rel}",
                            n=2,
                        )
                    )

                files.append(
                    {
                        "path": "/workspace" + rel,
                        "rel": rel,
                        "status": status,
                        "clean_mergeable": clean,
                        "human_changed": h_changed,
                        "agent_changed": a_changed,
                        "human_state": h_state,
                        "agent_state": a_state,
                        "human_diff": _diff_text(base_b, h_b, "Human(Δ_H)") if h_changed else "",
                        "agent_diff": _diff_text(base_b, a_b, "Agent(Δ_A)") if a_changed else "",
                    }
                )

            base_files = sorted(self._collect_all_files(self.base_dir))
            return {
                "epoch": f"E{self.epoch}",
                "epoch_num": self.epoch,
                "base_file_count": len(base_files),
                "human_delta_count": sum(1 for f in files if f["human_changed"]),
                "agent_delta_count": sum(1 for f in files if f["agent_changed"]),
                "conflict_count": sum(1 for f in files if f["status"] == "conflict"),
                "files": files,
                "stats": dict(self.stats),
                "recent_io": list(self.io_events)[-40:],
            }

    def commit(self, scope: str = "merge_all", resolutions: dict[str, str] | None = None) -> dict[str, Any]:
        """
        Atomically create Epoch E_{k+1} from Base(E_k) + deltas.
        scope:
          - 'merge_all': merge both Δ_H and Δ_A into new Base(E_{k+1}) via 3-way merge.
          - 'human_only': promote only Δ_H into Base(E_{k+1}), preserving Δ_A.
        resolutions: optional map {rel_path: 'keep_human' | 'keep_agent' | 'keep_both'} for conflicts.
        """
        resolutions = resolutions or {}
        with self.lock:
            info = self.inspect_changes()
            if scope == "merge_all":
                unresolved = [
                    f["rel"]
                    for f in info["files"]
                    if f["status"] == "conflict" and f["rel"] not in resolutions
                ]
                if unresolved:
                    return {
                        "ok": False,
                        "error": "unresolved_conflicts",
                        "conflicts": unresolved,
                        "epoch": f"E{self.epoch}",
                    }

            next_epoch = self.epoch + 1
            next_dir = self.epochs_dir / f"E{next_epoch}"
            if next_dir.exists():
                shutil.rmtree(next_dir)
            shutil.copytree(self.base_dir, next_dir)

            applied: list[dict[str, str]] = []
            for f in info["files"]:
                rel = f["rel"]
                sub = rel.lstrip("/")
                target = next_dir / sub
                bpath = self.base_dir / sub
                base_b = bpath.read_bytes() if bpath.is_file() else b""
                h_state, h_b = self._effective_state("human", rel)
                a_state, a_b = self._effective_state("agent", rel)

                if scope == "human_only":
                    if not f["human_changed"]:
                        continue
                    if h_state == "deleted":
                        target.unlink(missing_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(h_b or b"")
                    applied.append({"path": "/workspace" + rel, "action": "human_promoted"})
                    continue

                # scope == "merge_all"
                st = f["status"]
                if st == "human_only":
                    if h_state == "deleted":
                        target.unlink(missing_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(h_b or b"")
                    applied.append({"path": "/workspace" + rel, "action": "human_fast_forward"})
                elif st == "agent_only":
                    if a_state == "deleted":
                        target.unlink(missing_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(a_b or b"")
                    applied.append({"path": "/workspace" + rel, "action": "agent_fast_forward"})
                elif st == "both_identical":
                    if h_state == "deleted":
                        target.unlink(missing_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(h_b or b"")
                    applied.append({"path": "/workspace" + rel, "action": "identical"})
                elif st == "both_clean_merge":
                    _, merged = self._three_way_merge(base_b, h_b or b"", a_b or b"")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(merged)
                    applied.append({"path": "/workspace" + rel, "action": "3way_merged"})
                elif st == "conflict":
                    choice = resolutions.get(rel, "keep_human")
                    if choice == "keep_human":
                        if h_state == "deleted":
                            target.unlink(missing_ok=True)
                        else:
                            target.parent.mkdir(parents=True, exist_ok=True)
                            target.write_bytes(h_b or b"")
                        applied.append({"path": "/workspace" + rel, "action": "conflict_keep_human"})
                    elif choice == "keep_agent":
                        if a_state == "deleted":
                            target.unlink(missing_ok=True)
                        else:
                            target.parent.mkdir(parents=True, exist_ok=True)
                            target.write_bytes(a_b or b"")
                        applied.append({"path": "/workspace" + rel, "action": "conflict_keep_agent"})
                    elif choice == "keep_both":
                        if h_state == "present":
                            target.parent.mkdir(parents=True, exist_ok=True)
                            target.write_bytes(h_b or b"")
                        if a_state == "present":
                            alt = target.with_name(target.stem + ".agent" + target.suffix)
                            alt.parent.mkdir(parents=True, exist_ok=True)
                            alt.write_bytes(a_b or b"")
                        applied.append({"path": "/workspace" + rel, "action": "conflict_keep_both"})

            # Clear merged deltas atomically while switching epoch
            self.epoch = next_epoch
            self._save_meta()
            self._clear_delta("human")
            if scope == "merge_all":
                self._clear_delta("agent")
            self.stats["merges"] += 1
            self._audit("commit", "human", {"scope": scope, "new_epoch": f"E{self.epoch}", "applied": applied})
            return {
                "ok": True,
                "epoch": f"E{self.epoch}",
                "applied": applied,
            }

    def _clear_delta(self, principal: str) -> None:
        dfiles = self.delta_files(principal)
        if dfiles.exists():
            shutil.rmtree(dfiles)
        dfiles.mkdir(parents=True, exist_ok=True)
        self.set_whiteouts(principal, set())

    def rollback_agent(self) -> dict[str, Any]:
        t0 = time.perf_counter()
        with self.lock:
            dropped = sorted(self._delta_touched_paths("agent"))
            self._clear_delta("agent")
            self.stats["rollbacks"] += 1
            ms = round((time.perf_counter() - t0) * 1000, 2)
            self._audit("rollback_agent", "human", {"dropped": dropped, "ms": ms})
            return {
                "ok": True,
                "epoch": f"E{self.epoch}",
                "dropped": ["/workspace" + r for r in dropped],
                "rollback_ms": ms,
            }


class PrincipalCoWFS(Operations):
    """FUSE Operations bound to a single principal ('human' or 'agent')."""

    def __init__(self, store: MVCCStore, principal: str, uid: int, gid: int) -> None:
        self.store = store
        self.principal = principal
        self.uid = uid
        self.gid = gid
        self._fds: dict[int, tuple[int, str]] = {}
        self._fd_lock = threading.Lock()
        self._next_fh = 10

    def _alloc_fh(self, real_fd: int, rel: str) -> int:
        with self._fd_lock:
            fh = self._next_fh
            self._next_fh += 1
            self._fds[fh] = (real_fd, rel)
            return fh

    def getattr(self, path: str, fh: int | None = None) -> dict[str, Any]:
        target, _ = self.store.resolve_read(self.principal, path)
        if target is None:
            raise FuseOSError(errno.ENOENT)
        st = os.lstat(target)
        mode = st.st_mode
        if stat.S_ISDIR(mode):
            mode = stat.S_IFDIR | 0o775
        elif stat.S_ISREG(mode):
            exec_bit = 0o111 if (mode & 0o111) else 0
            mode = stat.S_IFREG | 0o664 | exec_bit
        return {
            "st_atime": st.st_atime,
            "st_ctime": st.st_ctime,
            "st_gid": self.gid,
            "st_mode": mode,
            "st_mtime": st.st_mtime,
            "st_nlink": st.st_nlink,
            "st_size": st.st_size,
            "st_uid": self.uid,
        }

    def readdir(self, path: str, fh: int) -> list[str]:
        return [".", ".."] + self.store.list_dir(self.principal, path)

    def statfs(self, path: str) -> dict[str, Any]:
        stv = os.statvfs(self.store.root)
        return {
            key: getattr(stv, key)
            for key in (
                "f_bavail", "f_bfree", "f_blocks", "f_bsize",
                "f_favail", "f_ffree", "f_files", "f_flag", "f_frsize", "f_namemax",
            )
        }

    def open(self, path: str, flags: int) -> int:
        acc = flags & os.O_ACCMODE
        wants_write = acc in (os.O_WRONLY, os.O_RDWR) or bool(flags & (os.O_TRUNC | os.O_APPEND | os.O_CREAT))
        if wants_write:
            dpath = self.store.ensure_copy_up(self.principal, path)
            layer = "Δ_H" if self.principal == "human" else "Δ_A"
            self.store.log_io(self.principal, "WRITE", path, layer)
            real_fd = os.open(dpath, flags, 0o664)
        else:
            target, layer = self.store.resolve_read(self.principal, path)
            if target is None:
                raise FuseOSError(errno.ENOENT)
            self.store.log_io(self.principal, "READ", path, layer)
            real_fd = os.open(target, os.O_RDONLY)
        return self._alloc_fh(real_fd, path)

    def create(self, path: str, mode: int, fi: Any = None) -> int:
        dpath = self.store.ensure_copy_up(self.principal, path)
        layer = "Δ_H" if self.principal == "human" else "Δ_A"
        self.store.log_io(self.principal, "CREATE", path, layer)
        real_fd = os.open(dpath, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o664)
        return self._alloc_fh(real_fd, path)

    def read(self, path: str, size: int, offset: int, fh: int) -> bytes:
        with self._fd_lock:
            real_fd, _ = self._fds[fh]
        return os.pread(real_fd, size, offset)

    def write(self, path: str, data: bytes, offset: int, fh: int) -> int:
        with self._fd_lock:
            real_fd, _ = self._fds[fh]
        return os.pwrite(real_fd, data, offset)

    def truncate(self, path: str, length: int, fh: int | None = None) -> None:
        if fh is not None and fh in self._fds:
            with self._fd_lock:
                real_fd, _ = self._fds[fh]
            os.ftruncate(real_fd, length)
            return
        dpath = self.store.ensure_copy_up(self.principal, path)
        with dpath.open("r+b") as f:
            f.truncate(length)

    def flush(self, path: str, fh: int) -> int:
        return 0

    def fsync(self, path: str, datasync: int, fh: int) -> int:
        with self._fd_lock:
            real_fd, _ = self._fds[fh]
        os.fsync(real_fd)
        return 0

    def release(self, path: str, fh: int) -> int:
        with self._fd_lock:
            entry = self._fds.pop(fh, None)
        if entry is not None:
            os.close(entry[0])
        return 0

    def mkdir(self, path: str, mode: int) -> None:
        with self.store.lock:
            rel = self.store.norm(path)
            dpath = self.store.delta_files(self.principal) / rel.lstrip("/")
            dpath.mkdir(parents=True, exist_ok=True)
            self.store.clear_whiteout_for(self.principal, rel)
            layer = "Δ_H" if self.principal == "human" else "Δ_A"
            self.store.log_io(self.principal, "MKDIR", rel, layer)

    def unlink(self, path: str) -> None:
        with self.store.lock:
            rel = self.store.norm(path)
            sub = rel.lstrip("/")
            dpath = self.store.delta_files(self.principal) / sub
            if dpath.exists() or dpath.is_symlink():
                dpath.unlink()
            if (self.store.base_dir / sub).exists():
                self.store.add_whiteout(self.principal, rel)
            layer = "Δ_H" if self.principal == "human" else "Δ_A"
            self.store.log_io(self.principal, "UNLINK", rel, layer)

    def rmdir(self, path: str) -> None:
        with self.store.lock:
            rel = self.store.norm(path)
            if self.store.list_dir(self.principal, rel):
                raise FuseOSError(errno.ENOTEMPTY)
            sub = rel.lstrip("/")
            dpath = self.store.delta_files(self.principal) / sub
            if dpath.is_dir():
                shutil.rmtree(dpath)
            if (self.store.base_dir / sub).exists():
                self.store.add_whiteout(self.principal, rel)
            layer = "Δ_H" if self.principal == "human" else "Δ_A"
            self.store.log_io(self.principal, "UNLINK", rel, layer)

    def rename(self, old: str, new: str) -> None:
        with self.store.lock:
            old_rel = self.store.norm(old)
            new_rel = self.store.norm(new)
            src, _ = self.store.resolve_read(self.principal, old_rel)
            if src is None:
                raise FuseOSError(errno.ENOENT)
            dst = self.store.delta_files(self.principal) / new_rel.lstrip("/")
            dst.parent.mkdir(parents=True, exist_ok=True)
            self.store.clear_whiteout_for(self.principal, new_rel)
            if dst.exists():
                if dst.is_dir():
                    shutil.rmtree(dst)
                else:
                    dst.unlink()
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
            # Remove old
            old_d = self.store.delta_files(self.principal) / old_rel.lstrip("/")
            if old_d.exists():
                if old_d.is_dir():
                    shutil.rmtree(old_d)
                else:
                    old_d.unlink()
            if (self.store.base_dir / old_rel.lstrip("/")).exists():
                self.store.add_whiteout(self.principal, old_rel)
            layer = "Δ_H" if self.principal == "human" else "Δ_A"
            self.store.log_io(self.principal, "RENAME", new_rel, layer)

    def chmod(self, path: str, mode: int) -> int:
        return 0

    def chown(self, path: str, uid: int, gid: int) -> int:
        return 0

    def utimens(self, path: str, times: tuple[float, float] | None = None) -> int:
        return 0


def start_control_server(store: MVCCStore, host: str, port: int) -> http.server.ThreadingHTTPServer:
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _json(self, code: int, obj: Any) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path in ("/status", "/diff"):
                self._json(200, store.inspect_changes())
            elif self.path == "/health":
                self._json(200, {"ok": True, "epoch": f"E{store.epoch}"})
            elif self.path == "/audit":
                lines = []
                if store.audit_path.exists():
                    lines = [json.loads(l) for l in store.audit_path.read_text().splitlines()[-50:] if l.strip()]
                self._json(200, {"entries": lines})
            else:
                self._json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            ln = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(ln).decode("utf-8")) if ln > 0 else {}
            if self.path == "/commit":
                res = store.commit(
                    scope=str(body.get("scope", "merge_all")),
                    resolutions=body.get("resolutions") or {},
                )
                self._json(200 if res.get("ok") else 409, res)
            elif self.path == "/rollback_agent":
                self._json(200, store.rollback_agent())
            else:
                self._json(404, {"error": "not_found"})

    srv = http.server.ThreadingHTTPServer((host, port), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default="/var/lib/postagi/store")
    ap.add_argument("--human-mnt", default="/workspace")
    ap.add_argument("--agent-mnt", default="/var/lib/postagi/mnt/agent")
    ap.add_argument("--human-uid", type=int, default=1001)
    ap.add_argument("--human-gid", type=int, default=1001)
    ap.add_argument("--agent-uid", type=int, default=1002)
    ap.add_argument("--agent-gid", type=int, default=1002)
    ap.add_argument("--control-port", type=int, default=18081)
    args = ap.parse_args()

    Path(args.human_mnt).mkdir(parents=True, exist_ok=True)
    Path(args.agent_mnt).mkdir(parents=True, exist_ok=True)
    store = MVCCStore(Path(args.store))
    start_control_server(store, "127.0.0.1", args.control_port)

    def _mount(principal: str, mnt: str, uid: int, gid: int) -> None:
        FUSE(
            PrincipalCoWFS(store, principal, uid, gid),
            mnt,
            nothreads=False,
            foreground=True,
            allow_other=True,
            fsname=f"postagi-{principal}",
        )

    th = threading.Thread(target=_mount, args=("human", args.human_mnt, args.human_uid, args.human_gid), daemon=True)
    ta = threading.Thread(target=_mount, args=("agent", args.agent_mnt, args.agent_uid, args.agent_gid), daemon=True)
    th.start()
    ta.start()
    print(f"PostAGI-CoWFS running: human={args.human_mnt}, agent={args.agent_mnt}, ctrl=127.0.0.1:{args.control_port}", flush=True)
    th.join()
    ta.join()


if __name__ == "__main__":
    main()
