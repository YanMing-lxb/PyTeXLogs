"""单文件多命名空间状态存储：多个工具共享一个状态文件时的唯一写入者。

设计要点（DO NOT BREAK）
------------------------
1. **一个项目一个文件**：``<auxdir>/.pytexmk_refcache.json``。PyTeXMK / PyTeXLogs
   以及未来的第三方工具都写这一个文件，绝不新增第二个状态文件。
2. **命名空间隔离**：每个写入者只拥有自己的顶层键（``pytexlogs`` / ``pytexmk``
   / ...）。读-改-写（read-modify-write）保证不会覆盖别人的键。
3. **schema v3 严格模式**：旧版扁平格式（v2，顶层直接放 ``keys`` /
   ``key_counts``）不再兼容，读到即丢弃。这样文件结构只有一种形态，无需
   维护双写逻辑。
4. **原子替换**：先写同目录临时文件再 ``os.replace``，保证 Ctrl+C 中断时不会
   留下半截 JSON——状态文件一旦损坏，整个"跨进程续编"能力就退化成重新编译。
5. **绝不因状态文件异常而中断主流程**：任何 IO / 解析错误都降级为"空骨架"，
   并把异常原因交给调用方决定是否提示。
"""

import json
import logging
import os
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

__all__ = [
    "PROJECT_STATE_FILENAME",
    "SCHEMA_VERSION",
    "ProjectStateStore",
]

logger = logging.getLogger(__name__)

#: 项目级状态文件名（所有工具共用这一个文件）
PROJECT_STATE_FILENAME = ".pytexmk_refcache.json"

#: 当前状态文件 schema 版本
SCHEMA_VERSION = 3

#: 锁文件后缀；与状态文件同目录
_LOCK_SUFFIX = ".lock"

#: 获取锁的最长等待时间（秒）；超时则放弃写入，让主流程继续
_DEFAULT_LOCK_TIMEOUT = 2.0


def _empty_state() -> dict[str, Any]:
    """返回一个符合当前 schema 的空状态骨架。"""
    return {"schema_version": SCHEMA_VERSION}


def _is_legacy_version(version: Any) -> bool:
    """是否为可安全升级的旧 schema 版本（小于当前版本的正整数）。"""
    return isinstance(version, int) and not isinstance(version, bool) and version < SCHEMA_VERSION


class ProjectStateStore:
    """项目状态文件的读写门面：命名空间隔离 + 原子写 + 可选文件锁。

    典型用法::

        store = ProjectStateStore(auxdir, jobname="main")
        build = store.get_namespace("pytexmk").get("build", {})
        store.update_namespace("pytexmk", build={"fingerprint": "..."})

    ``jobname`` 目前只用于日志与将来的多主文件场景；状态文件本身按
    ``auxdir`` 定位，同一 auxdir 下的多个 jobname 共享一份文件、各自占一个键。
    """

    def __init__(
        self,
        auxdir: str | Path,
        jobname: str | None = None,
        *,
        filename: str = PROJECT_STATE_FILENAME,
        lock_timeout: float = _DEFAULT_LOCK_TIMEOUT,
    ) -> None:
        """初始化：定位状态文件路径，记录锁超时时间。"""
        self.auxdir = Path(auxdir)
        self.jobname = jobname or "default"
        self.path = self.auxdir / filename
        self.lock_path = self.auxdir / f"{filename}{_LOCK_SUFFIX}"
        self.lock_timeout = lock_timeout
        #: 最近一次 ``load()`` 是否因 schema 版本不兼容而丢弃了文件内容。
        #: ``_mutate`` 据此拒绝写盘：未来版本/其他工具的数据不能被空骨架覆盖。
        #: 旧版扁平格式（v2 及更早）不适用——它没有任何工具的命名空间，
        #: 丢弃后升级为当前 schema 是安全的。文件缺失或损坏（坏 JSON/顶层
        #: 非 dict）也不算版本不兼容，仍允许降级覆盖。
        self._version_incompatible = False

    # ---------------------------------------------------------------- 读取

    def load(self) -> dict[str, Any]:
        """读取完整状态字典；文件缺失/损坏/版本不符时返回空骨架。

        严格 v3：遇到 ``schema_version`` 不为 3 的文件直接丢弃内容（仅记日志），
        这样无需维护旧格式迁移分支。
        """
        self._version_incompatible = False
        if not self.path.exists():
            return _empty_state()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            logger.debug("状态文件无法解析，按空状态处理: %s (%s)", self.path, exc)
            return _empty_state()
        if not isinstance(raw, dict):
            logger.debug("状态文件顶层不是对象，按空状态处理: %s", self.path)
            return _empty_state()
        version = raw.get("schema_version")
        if version != SCHEMA_VERSION:
            # v2 及更早是已废弃的扁平格式，内容里没有其他工具的命名空间，
            # 下次写入时安全升级；只有未来版本（或无法识别的版本值）才可能
            # 带着本库不认识的数据，必须拒绝写盘。
            self._version_incompatible = not _is_legacy_version(version)
            logger.warning(
                "状态文件 schema 版本不受支持（%s，需要 %s），已忽略其内容: %s",
                version,
                SCHEMA_VERSION,
                self.path,
            )
            return _empty_state()
        return raw

    def get_namespace(self, name: str) -> dict[str, Any]:
        """读取某个工具命名空间；不存在或类型异常时返回空字典。"""
        namespace = self.load().get(name)
        if isinstance(namespace, dict):
            return namespace
        return {}

    def get_build(self) -> dict[str, Any]:
        """读取 PyTeXMK 的构建状态段（``pytexmk.build``）。"""
        build = self.get_namespace("pytexmk").get("build")
        if isinstance(build, dict):
            return build
        return {}

    def get_refs(self) -> dict[str, Any]:
        """读取 PyTeXLogs 的引用缓存段（``pytexlogs.refs``）。"""
        refs = self.get_namespace("pytexlogs").get("refs")
        if isinstance(refs, dict):
            return refs
        return {}

    # ---------------------------------------------------------------- 写入

    def update_namespace(self, name: str, **kwargs: Any) -> bool:
        """对某个命名空间做浅合并写入；返回是否真正写盘。

        只替换 ``kwargs`` 中出现的键，命名空间内其它键原样保留。
        """
        return self._mutate(lambda state: self._merge_namespace(state, name, kwargs))

    def update_build(self, **kwargs: Any) -> bool:
        """更新 ``pytexmk.build`` 下的若干键（读-改-写全程在锁内完成）。"""
        return self._update_section("pytexmk", "build", kwargs)

    def update_refs(self, **kwargs: Any) -> bool:
        """更新 ``pytexlogs.refs`` 下的若干键（读-改-写全程在锁内完成）。"""
        return self._update_section("pytexlogs", "refs", kwargs)

    def replace_namespace(self, name: str, value: dict[str, Any]) -> bool:
        """整体替换某个命名空间（该命名空间自己的数据，不涉及别人）。"""
        return self._mutate(lambda state: self._set_namespace(state, name, value))

    def remove_namespace(self, name: str) -> bool:
        """删除某个命名空间，其它命名空间原样保留。

        用于"清理辅助文件"这类场景：调用方只该丢掉自己的状态，不能连带
        抹掉别的工具（例如 pytexlogs 的引用缓存）。
        """
        return self._mutate(lambda state: state.pop(name, None))

    def clear(self) -> bool:
        """清空本工具（PyTeXMK）的状态；文件里已无其它工具数据时顺带删除文件。

        0.6.1 起不再整份 ``unlink``：直接删文件会连带抹掉 ``pytexlogs.refs``
        等别人的命名空间，与"多工具共享一个文件、各自只删自己命名空间"的规则冲突。
        删除空文件与删命名空间放在同一把锁内完成，避免锁外读-判-删期间别人写入
        的新命名空间被连带删除。
        """
        return self._mutate(lambda state: state.pop("pytexmk", None), prune=True)

    # ------------------------------------------------------------ 内部实现

    #: 不属于任何工具的元数据键；仅剩这些键时说明状态文件已无业务数据
    _META_KEYS = frozenset({"schema_version", "timestamp", "jobs"})

    def _update_section(self, namespace: str, section: str, updates: dict[str, Any]) -> bool:
        """更新 ``<namespace>.<section>`` 下的键；整段读-改-写都在锁内完成。

        0.6.1 修复：旧实现先在锁外 ``get_build()/get_refs()`` 读一份快照再写回，
        锁内重新 load 时会把这份**过期快照**合并进去，并发场景（``--watch`` 与
        多个子项目、或 PyTeXMK + PyTeXLogs 同时写）会互相覆盖丢键。
        """

        def _apply(state: dict[str, Any]) -> None:
            ns = state.get(namespace)
            if not isinstance(ns, dict):
                ns = {}
            target = ns.get(section)
            if not isinstance(target, dict):
                target = {}
            target.update(updates)
            ns[section] = target
            state[namespace] = ns

        return self._mutate(_apply)

    @staticmethod
    def _merge_namespace(state: dict[str, Any], name: str, updates: dict[str, Any]) -> None:
        """把 updates 浅合并进 state[name]。"""
        target = state.get(name)
        if not isinstance(target, dict):
            target = {}
        target.update(updates)
        state[name] = target

    @staticmethod
    def _set_namespace(state: dict[str, Any], name: str, value: dict[str, Any]) -> None:
        """整体设置 state[name]。"""
        state[name] = value

    def _mutate(self, mutator, *, prune: bool = False) -> bool:
        """在锁内读-改-写，原子落盘；任何异常都不外抛。

        ``prune=True`` 时，若 mutator 执行后只剩元数据键，直接在锁内删除文件，
        不再写入一个空壳。
        """
        try:
            self.auxdir.mkdir(parents=True, exist_ok=True)
            with self._locked() as acquired:
                if not acquired:
                    # 拿不到锁就放弃本次写入：宁可丢一次更新，也不能无锁覆盖
                    # 别人刚写好的键（0.4.x 里是“未获锁仍照常写”，锁形同虚设）。
                    logger.warning("状态文件锁超时或被占用，跳过本次写入: %s", self.path)
                    return False
                state = self.load()
                if self._version_incompatible:
                    # 版本不符时 load() 返回空骨架；若照常写入，会把未来版本或
                    # 其他工具写在同一文件里的命名空间整份覆盖（实测 v4 文件丢
                    # pytexmk.build）。这里直接放弃本次写入，文件原样保留。
                    logger.warning("状态文件 schema 版本不兼容，放弃写入以免覆盖: %s", self.path)
                    return False
                mutator(state)
                if prune and not (set(state) - self._META_KEYS):
                    try:
                        self.path.unlink(missing_ok=True)
                    except OSError as exc:
                        logger.debug("删除空状态文件失败: %s (%s)", self.path, exc)
                    return True
                state["schema_version"] = SCHEMA_VERSION
                if self.jobname:
                    state.setdefault("jobs", {})
                    jobs = state["jobs"]
                    if isinstance(jobs, dict):
                        jobs[self.jobname] = {"updated_at": _now_iso()}
                state["timestamp"] = _now_iso()
                self._atomic_write(state)
            return True
        except Exception as exc:
            logger.warning("写入状态文件失败（不影响主流程）: %s (%s)", self.path, exc)
            return False

    def _atomic_write(self, state: dict[str, Any]) -> None:
        """写同目录临时文件后 Path.replace，保证读者永远看到完整文件。"""
        payload = json.dumps(state, ensure_ascii=False, indent=2, sort_keys=False)
        fd, tmp_name = tempfile.mkstemp(dir=str(self.auxdir), prefix=f".{self.path.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            Path(tmp_name).replace(self.path)
        except BaseException:
            with suppress(OSError):
                Path(tmp_name).unlink(missing_ok=True)
            raise

    @contextmanager
    def _locked(self) -> Iterator[bool]:
        """尽力而为的文件锁：占用则短暂轮询，超时则放弃写入（降级而非报错）。

        yielded 值为「是否真正持有锁」；调用方必须检查并据此决定是否写盘。
        状态文件丢一次更新只会让下一次编译多跑一轮，属于可接受降级。
        """
        acquired = False
        try:
            acquired = self._try_acquire()
            if not acquired:
                logger.debug("状态文件被其它进程占用，跳过本次写入: %s", self.lock_path)
            yield acquired
        finally:
            if acquired:
                with suppress(OSError):
                    self.lock_path.unlink(missing_ok=True)

    def _try_acquire(self) -> bool:
        """尝试创建锁文件；超时返回 False。"""
        deadline = time.monotonic() + max(0.0, self.lock_timeout)
        while True:
            try:
                fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                self._break_stale_lock()
                if time.monotonic() >= deadline:
                    return False
                time.sleep(0.02)
                continue
            except OSError:
                return False
            os.close(fd)
            return True

    def _break_stale_lock(self) -> None:
        """清理明显过期的锁（进程被 kill 时留下的），避免永久锁死。"""
        try:
            mtime = self.lock_path.stat().st_mtime
        except OSError:
            return
        if time.time() - mtime > 30.0:
            with suppress(OSError):
                self.lock_path.unlink(missing_ok=True)


def _now_iso() -> str:
    """当前本地时区的 ISO 时间字符串（带偏移）。"""
    return datetime.now(tz=UTC).astimezone().isoformat()
