"""Checks of the acceptance test, one module per task: ``t<id>_<topic>.py``.

Every module here (names starting with ``_`` are skipped) is imported automatically
and contributes the ``Check`` objects in its ``CHECKS`` list. A step of PIANO.md §6
with no check is reported as "saltato (abilitato da …)", never as green.

Adding the checks of a task (example for T10, step 1)::

    # flow_steps/t10_recipes.py
    from flowlib import Check, FlowContext

    def recipe_with_sections(ctx: FlowContext) -> None:
        resp = ctx.post("/api/recipes", {"title": "Flow: pasta al pesto", ...})
        ctx.expect_status(resp, 201, "POST /api/recipes")
        ctx.state["recipes.pesto_id"] = resp.json()["id"]   # used by later steps

    CHECKS = [Check(step=1, task="T10", name="ricetta con sezioni", run=recipe_with_sections)]

Rules: only the standard library; addresses from ``ctx`` (never hardcoded); data
created through the API like a user would, with names of its own (the instance may be
the owner's: never touch data the check did not create); "today" passed explicitly as
``?today=`` (never the server's date); fixture pages via ``ctx.fixture_url(name)``
(files in ``backend/tests/fixtures/pages/``); ``order`` sorts the checks of a step.
Checks must be repeatable: running flow_check twice on the same instance stays green.
"""
