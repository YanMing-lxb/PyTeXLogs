"""追加 B：unknown 模式（无 aux/bcf）引用报告不得拿旧缓存键冒充当前键。

正确口径：
- 缓存文件原样保留（不清空、不回写）；
- 报告侧 ``tracked=False``，计数字段全部为 0。
"""

from __future__ import annotations

from pathlib import Path

from pytexlogs import ProjectStateStore, run_pipeline

SAMPLE_LOG = "! Undefined control sequence.\nl.5 \\foobar\n"


def test_unknown_mode_report_does_not_reuse_old_cache_keys(tmp_path: Path) -> None:
    """预置 oldkey 缓存 + 无 aux/bcf：缓存保留，报告计数字段全部为 0。"""
    aux = tmp_path / "aux"
    aux.mkdir()
    store = ProjectStateStore(aux, "main")
    store.update_refs(keys=["oldkey"], key_counts={"oldkey": 1})

    # 只有 .log，没有 .aux / .bcf → detect_mode() == "unknown"。
    (aux / "main.log").write_text(SAMPLE_LOG, encoding="utf-8")

    report = run_pipeline(jobname="main", auxdir=aux, print_terminal=False)

    refs = report.references
    # 报告侧不得把旧键当成当前键。
    assert refs.tracked is False
    assert refs.mode == "unknown"
    assert refs.total == 0
    assert refs.added_count == 0
    assert refs.removed_count == 0
    assert refs.unchanged_count == 0

    # 缓存文件原样保留，未被空集合覆盖。
    cached = ProjectStateStore(aux, "main").get_refs()
    assert cached.get("keys") == ["oldkey"]
    assert cached.get("key_counts") == {"oldkey": 1}
