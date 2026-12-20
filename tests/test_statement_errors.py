"""Exercise the statement pipeline and CLI with simulated sandbox results."""

from types import SimpleNamespace

import pytest

from olympdev.frontend.cli.main import Workbench, cmd_statement
from olympdev.frontend.view import StatementResultView
from olympdev.isolate import IsolateMeta
from olympdev.problem.build import _build_answer_batch
from olympdev.problem.package import ProblemPackage
from olympdev.problem.statement import SampleEntry, sample_sources
from olympdev.problem.types import ProblemTest
from olympdev.settings import get_settings
from olympdev.worker.job import JobStatus
from olympdev.worker.jobs.compile import CompileJob, CompileJobResult
from olympdev.worker.jobs.sandbox import SandboxJobResult
from olympdev.worker.jobs.tool_run import CheckerJob, ValidatorJob
from olympdev.worker.pipeline import NextJobStatus, PipelineContext, ScheduledJob
from olympdev.worker.pipelines.statement import StatementBuildInput, StatementPipeline


@pytest.mark.parametrize("failure,expected", [
    ("compile", "compilation failed"),
    ("validator", "validator failed"),
    ("solution", "solution failed"),
    ("checker", "checker failed"),
    ("empty", "produced no answer"),
])
def test_statement_reports_sample_failure(
    storage, aplusb_dir, failure, expected, monkeypatch, capsys, tmp_path
):
    package = ProblemPackage.load(aplusb_dir)
    batch = _build_answer_batch(
        storage, package, [("sample-0", package.configuration.samples[0])],
        settings=get_settings(),
    )
    args = StatementBuildInput(
        file_digests=[], file_paths=[], command=["latexmk", 0],
        output_relpath="statement.pdf", answer_testing_digests=[batch],
    )
    pipeline = StatementPipeline()
    context = PipelineContext(storage=storage, input_digest=args.upload(storage))
    empty = storage.upload_bytes(b"")
    diagnostic = storage.upload_bytes(b"problem on line 1")
    for _ in range(12):
        step = pipeline.get_next_job(context)
        if step is NextJobStatus.FINISHED:
            break
        assert isinstance(step, ScheduledJob)
        job = step.job
        if isinstance(job, CompileJob):
            role = "compile"
        elif isinstance(job, ValidatorJob):
            role = "validator"
        elif isinstance(job, CheckerJob):
            role = "checker"
        else:
            role = "solution"
        failed = role == failure
        meta = IsolateMeta(exitcode=int(failed), status="RE" if failed else "OK")
        job.job_status = JobStatus.COMPLETED
        if role == "compile":
            if failed:
                job.job_status = JobStatus.FAILED
            job.job_result = CompileJobResult(
                stdout_digest=empty, stderr_digest=diagnostic if failed else empty,
                meta=meta, program_digest=None if failed else storage.upload_bytes(b"binary"),
            ).upload(storage)
        else:
            job.job_result = SandboxJobResult(
                stdout_digest=empty if failure == "empty" else storage.upload_bytes(b"13"),
                stderr_digest=diagnostic if failed else empty, meta=meta,
            ).upload(storage)

    assert not pipeline.has_step("compile")
    view = StatementResultView.from_pipeline(pipeline, storage)
    workbench = SimpleNamespace(storage=storage, statement=lambda lang: view)
    monkeypatch.setattr(Workbench, "open", lambda *a, **kw: workbench)
    out = tmp_path / "statement.pdf"
    command = SimpleNamespace(
        contest=True, problem=None, lang="en", out=out, target=aplusb_dir, jobs=1,
    )
    assert cmd_statement(command) == 1
    assert not out.exists()
    error = capsys.readouterr().err
    assert "aplusb" in error and expected in error
    if failure != "compile":
        assert "sample-0" in error
    if failure != "empty":
        assert "problem on line 1" in error


def test_empty_static_answer(tmp_path):
    output = tmp_path / "sample.out"
    output.write_bytes(b" \n")
    sample = SampleEntry(
        stem="sample-0", input_path=tmp_path / "sample.in", output_path=output,
        source_test=ProblemTest(input_file="sample.in", output_file="sample.out"),
    )
    with pytest.raises(ValueError, match="empty sample answer.*sample.out"):
        sample_sources([sample])
