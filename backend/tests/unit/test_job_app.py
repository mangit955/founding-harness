from founding.apps import build_jobs


def test_building_the_job_app_twice_keeps_task_names() -> None:
    build_jobs()
    assert {"sdr:summarize_lead", "sdr:sweep", "evals:run", "evals:recover_stalled_jobs"} <= set(
        build_jobs().tasks
    )
