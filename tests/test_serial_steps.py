from firmgrid.node.serial_steps import StepRunner
from firmgrid.results import JobStatus, StepStatus
from firmgrid.spec import JobSpec
from tests.conftest import FakeBoard


def _runner(spec_dict, board, clock):
    return StepRunner(board, JobSpec.model_validate(spec_dict), clock=clock, sleep=clock.sleep)


def test_happy_path(spec_dict, clock):
    board = FakeBoard(clock, {"reset": b"rom...\nboot: ready\n", "ping\n": b"pong\n"})
    status, steps, summary = _runner(spec_dict, board, clock).run()
    assert status is JobStatus.PASSED, summary
    assert [s.status for s in steps] == [StepStatus.PASSED] * 4
    assert board.resets == 1
    assert board.written == b"ping\n"


def test_expect_times_out_and_skips_the_rest(spec_dict, clock):
    board = FakeBoard(clock, {"reset": b"boot: ready\n"})  # never answers ping
    runner = _runner(spec_dict, board, clock)
    status, steps, summary = runner.run()
    assert status is JobStatus.FAILED
    assert steps[3].status is StepStatus.FAILED
    assert "'pong' not seen within 5" in summary


def test_output_before_send_does_not_satisfy_later_expect(spec_dict, clock):
    # "pong" arrives at boot, before we send ping. The final expect must not match it.
    board = FakeBoard(clock, {"reset": b"boot: ready\npong\n"})
    status, _, _ = _runner(spec_dict, board, clock).run()
    assert status is JobStatus.FAILED


def test_fail_pattern_stops_the_job(spec_dict, clock):
    board = FakeBoard(
        clock, {"reset": b"boot: ready\n", "ping\n": b"Guru Meditation Error: Core 0 panic'ed\n"}
    )
    status, steps, summary = _runner(spec_dict, board, clock).run()
    assert status is JobStatus.FAILED
    assert "fail pattern" in summary
    assert steps[3].status is StepStatus.FAILED


def test_job_timeout_caps_every_step(spec_dict, clock):
    spec_dict["timeout_s"] = 3
    spec_dict["steps"] = [{"wait_s": 2}, {"expect": "never", "timeout_s": 100}]
    status, _, summary = _runner(spec_dict, FakeBoard(clock), clock).run()
    assert status is JobStatus.FAILED
    assert "job timeout" in summary
    assert clock.now < 10


def test_transcript_keeps_everything(spec_dict, clock):
    board = FakeBoard(clock, {"reset": b"boot: ready\n", "ping\n": b"pong\n"})
    runner = _runner(spec_dict, board, clock)
    runner.run()
    assert runner.transcript == "boot: ready\npong\n"
