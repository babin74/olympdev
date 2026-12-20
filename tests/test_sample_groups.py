import pytest
from pydantic import ValidationError

from olympdev.problem.scoring import check_solution_group_tags, score_solution
from olympdev.problem.statement import render_subtask_table
from olympdev.problem.types import ProblemConfiguration, ProblemSolution
from olympdev.worker.pipelines.problem_testing import _resolve_valid_argv
from olympdev.worker.verdict import Verdict


def configuration(**overrides):
    data = {
        "time_limit_ms": 1000,
        "memory_limit_mb": 64,
        "mode": "group-points",
        "score_dependencies": True,
        "groups": [
            {"id": 3, "points": 50, "depends_on": [1, 2]},
            {"id": 1, "points": 10, "depends_on": [0]},
            {"id": 2, "points": 20, "depends_on": [0]},
            {"id": 0, "name": "У", "points": 0},
            {"id": 4, "points": 20},
        ],
        "samples": [{"input_file": "sample", "group_id": 0}],
        "tests": [{"input_file": str(i), "group_id": i} for i in range(1, 5)],
    }
    return ProblemConfiguration.model_validate(data | overrides)


def test_sample_failure_propagates_once_through_diamond():
    config = configuration()
    verdicts = {str(i): Verdict.OK for i in range(1, 5)}
    verdicts["sample"] = Verdict.WA
    report = score_solution(config, verdicts)
    assert report.total_points == 20
    for i in range(4):
        assert report.group(i).failing_tests == ["sample"]
    solution = ProblemSolution(
        file="test.cpp", tag="WA", group_tags={str(i): "WA" for i in range(4)}
    )
    assert all(v is None for v in check_solution_group_tags(config, solution, verdicts).values())
    verdicts["sample"] = Verdict.OK
    assert score_solution(config, verdicts).total_points == 100


def test_zero_is_a_validator_group_and_is_rendered_as_samples():
    config = configuration()
    assert _resolve_valid_argv(config.samples[0], config) == ["--group", "0"]
    tex = render_subtask_table(config.groups, lang="ru", score_dependencies=True)
    assert "Необходимые группы: У." in tex
    assert "SubtaskWithCost{0}" not in tex


def test_dependencies_are_opt_in():
    config = configuration(score_dependencies=False)
    verdicts = {str(i): Verdict.OK for i in range(1, 5)}
    assert score_solution(config, verdicts).total_points == 100


def test_ungrouped_sample_is_not_scored():
    config = configuration(samples=[{"input_file": "sample"}])
    verdicts = {str(i): Verdict.OK for i in range(1, 5)}
    assert score_solution(config, verdicts).total_points == 100


def test_invalid_sample_group_and_cycle_are_rejected():
    with pytest.raises(ValidationError, match="unknown group_id"):
        configuration(samples=[{"input_file": "sample", "group_id": 9}])
    with pytest.raises(ValidationError, match="cycle"):
        configuration(groups=[
            {"id": 0, "points": 0, "depends_on": [1]},
            {"id": 1, "points": 100, "depends_on": [0]},
        ])
