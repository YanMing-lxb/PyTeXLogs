"""PipelineMeta / ParseFailure 派生访问器：可用性、完整性、失败步骤去重回归。"""

from pytexlogs import ParsedPipelineReport, ParseFailure, PipelineMeta


def test_is_available_only_true_counts() -> None:
    assert PipelineMeta(log_available=True).is_available is True
    assert PipelineMeta(log_available=False).is_available is False
    assert PipelineMeta(log_available=None).is_available is False


def test_is_complete_treats_none_as_unknown_not_failure() -> None:
    assert PipelineMeta(diagnostics_complete=True).is_complete is True
    assert PipelineMeta(diagnostics_complete=None).is_complete is True
    assert PipelineMeta(diagnostics_complete=False).is_complete is False


def test_parse_failure_steps_dedup_preserve_order() -> None:
    meta = PipelineMeta(
        parse_failures=[
            ParseFailure(step="biber", error_type="read_error", message="missing .bcf"),
            ParseFailure(step="latex", error_type="no_result", message="no log"),
            ParseFailure(step="biber", error_type="read_error", message="again"),
        ]
    )
    assert meta.parse_failure_steps() == ["biber", "latex"]
    assert meta.parse_failures_text() == "biber: missing .bcf；latex: no log"


def test_parse_failures_text_empty_without_failures() -> None:
    assert PipelineMeta().parse_failures_text() == ""
    assert PipelineMeta().parse_failure_steps() == []


def test_short_text_message_optional() -> None:
    assert ParseFailure(step="latex", error_type="no_result", message="  ").short_text() == "latex"
    assert ParseFailure(step="bibtex", error_type="read_error", message="boom").short_text() == "bibtex: boom"


def test_report_passthrough_delegates_to_pipeline() -> None:
    report = ParsedPipelineReport(pipeline=PipelineMeta(log_available=True, diagnostics_complete=False))
    assert report.is_available is True
    assert report.is_complete is False

    unknown = ParsedPipelineReport()
    assert unknown.is_available is False
    assert unknown.is_complete is True
