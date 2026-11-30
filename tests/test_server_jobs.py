"""The job queue: claims, leases, and what survives a restart."""

import pytest

from sheeets.server import jobs
from sheeets.server.config import Settings
from sheeets.server.progress import ProgressEvent
from sheeets.server.store import Store


@pytest.fixture
def store(tmp_path):
    store = Store(Settings(data=tmp_path, lease_seconds=600))
    with store.db() as db:
        db.execute("INSERT INTO accounts VALUES ('a', 'me', 'x', 0)")
        db.execute("INSERT INTO pieces (id, account_id, title, created) VALUES ('p', 'a', 't', 0)")
    return store


def event(done=1, total=2):
    return ProgressEvent(stage="Reading with copisteria", done=done, total=total, line="x")


def test_two_workers_never_claim_the_same_job(store):
    jobs.enqueue(store, "p", now=0)
    first = jobs.claim(store, "w1", now=1)
    second = jobs.claim(store, "w2", now=2)
    assert first is not None and second is None


def test_jobs_are_claimed_oldest_first(store):
    old = jobs.enqueue(store, "p", now=0)
    jobs.enqueue(store, "p", now=5)
    assert jobs.claim(store, "w1", now=10).id == old


def test_a_job_whose_worker_went_quiet_is_claimed_again_after_its_lease(store):
    job = jobs.enqueue(store, "p", now=0)
    jobs.claim(store, "w1", now=0)
    assert jobs.claim(store, "w2", now=600) is None
    again = jobs.claim(store, "w2", now=601)
    assert again.id == job and again.worker_id == "w2"
    with pytest.raises(jobs.LostLease):
        jobs.report(store, job, "w1", event(), now=602)


def test_progress_renews_the_lease(store):
    job = jobs.enqueue(store, "p", now=0)
    jobs.claim(store, "w1", now=0)
    jobs.report(store, job, "w1", event(), now=500)
    assert jobs.claim(store, "w2", now=900) is None
    row = jobs.get(store, job)
    assert (row.stage, row.done, row.total) == ("Reading with copisteria", 1, 2)


def test_after_a_restart_running_jobs_are_queued_and_queued_stay_queued(store):
    running = jobs.enqueue(store, "p", now=0)
    queued = jobs.enqueue(store, "p", now=1)
    jobs.claim(store, "w1", now=2)
    jobs.recover(store)
    assert jobs.get(store, running).state == "queued"
    assert jobs.get(store, running).worker_id is None
    assert jobs.get(store, queued).state == "queued"


def test_a_finished_job_records_its_version_and_a_failed_one_its_reason(store):
    one = jobs.enqueue(store, "p", now=0)
    two = jobs.enqueue(store, "p", now=1)
    jobs.claim(store, "w1", now=2)
    jobs.claim(store, "w2", now=2)
    jobs.finish(store, one, "w1", "v1", now=3)
    jobs.fail(store, two, "w2", "copisteria found no music on page001.png", now=3)
    assert (jobs.get(store, one).state, jobs.get(store, one).version_id) == ("done", "v1")
    assert jobs.get(store, two).state == "failed"
    assert "no music" in jobs.get(store, two).error


def test_a_worker_cannot_finish_a_job_it_no_longer_holds(store):
    job = jobs.enqueue(store, "p", now=0)
    jobs.claim(store, "w1", now=0)
    jobs.claim(store, "w2", now=700)
    with pytest.raises(jobs.LostLease):
        jobs.finish(store, job, "w1", "v1", now=701)


def test_a_job_whose_lease_ran_out_is_shown_as_queued(store):
    """Nothing looked at the lease, so a job whose only worker had died showed
    "Reading with audiveris · 4 of 9" for ever (review finding I3)."""
    job = jobs.enqueue(store, "p", now=0)
    jobs.claim(store, "w1", now=0)
    jobs.report(store, job, "w1", event(4, 9), now=10)
    assert jobs.get(store, job).as_dict(now=100)["state"] == "running"
    shown = jobs.get(store, job).as_dict(now=10_000)
    assert (shown["state"], shown["done"], shown["total"]) == ("queued", None, None)
    assert shown["stage"] == "Waiting for a worker"


def test_a_job_that_keeps_stopping_its_worker_is_failed_and_the_queue_moves_on(store):
    """A piece that crashed the worker was handed back for ever, oldest first,
    and every later upload waited behind it (review finding I7)."""
    poison = jobs.enqueue(store, "p", now=0)
    later = jobs.enqueue(store, "p", now=1)
    for attempt in range(jobs.MAX_ATTEMPTS):
        assert jobs.claim(store, f"w{attempt}", now=attempt * 1000).id == poison
    assert jobs.claim(store, "w9", now=10_000).id == later
    failed = jobs.get(store, poison)
    assert failed.state == "failed"
    assert failed.error == f"The worker stopped while reading this piece {jobs.MAX_ATTEMPTS} times."


def test_a_worker_only_claims_its_own_accounts_jobs(store):
    """Review finding I8: every query scoped to the account."""
    with store.db() as db:
        db.execute("INSERT INTO accounts VALUES ('b', 'you', 'x', 0)")
        db.execute("INSERT INTO pieces (id, account_id, title, created) VALUES ('q', 'b', 't', 0)")
    jobs.enqueue(store, "q", now=0)
    mine = jobs.enqueue(store, "p", now=1)
    assert jobs.claim(store, "w1", account_id="a", now=2).id == mine
    assert jobs.claim(store, "w1", account_id="a", now=3) is None
