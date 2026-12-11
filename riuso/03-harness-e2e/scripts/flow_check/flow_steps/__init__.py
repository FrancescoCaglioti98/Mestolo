"""Checks of the acceptance test, one module per task: ``t<id>_<topic>.py``.

Every module here (names starting with ``_`` are skipped) is imported automatically
and contributes the ``Check`` objects in its ``CHECKS`` list. A step of PIANO.md §6
with no check is reported as "saltato (task non ancora mergiato: …)", never as green.

Adding the checks of a task (example for T12, step 1)::

    # flow_steps/t12_people.py
    from flowlib import Check, FlowContext

    def create_people(ctx: FlowContext) -> None:
        resp = ctx.post("/api/people", {"name": "Ospite", ...})
        ctx.expect_status(resp, 201, "POST /api/people")
        ctx.state["people.guest_id"] = resp.json()["id"]   # used by later steps

    CHECKS = [Check(step=1, task="T12", name="persone e ospite", run=create_people)]

Rules: only the standard library; addresses from ``ctx`` (never hardcoded); data
created through the API like a user would; fixture pages via ``ctx.fixture_url(name)``
(files in ``backend/tests/fixtures/pages/``); ``order`` sorts the checks of a step.
"""
