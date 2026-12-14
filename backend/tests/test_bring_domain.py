"""Which Bring! list receives the shopping (T43, ``app.domain.bring.choose_list``)."""

import pytest

from app.domain.bring import BringList, ListChoiceProblem, choose_list

HOME = BringList(id="list-home", name="Casa")
WORK = BringList(id="list-work", name="Ufficio  Milano")


@pytest.mark.parametrize(
    ("lists", "chosen", "expected"),
    [
        ([HOME, WORK], "list-work", WORK),  # chosen in the menu (the id)
        ([HOME, WORK], " ufficio milano ", WORK),  # a name typed before T43
        ([HOME], None, HOME),  # nothing chosen, only one list: no tap needed
        ([HOME], "  ", HOME),
        ([HOME, WORK], None, ListChoiceProblem.not_chosen),
        ([HOME, WORK], "list-deleted", ListChoiceProblem.not_found),
        ([HOME], "list-deleted", ListChoiceProblem.not_found),  # never another list silently
        ([], None, ListChoiceProblem.no_lists),
        ([], "list-home", ListChoiceProblem.no_lists),
    ],
)
def test_choose_list(
    lists: list[BringList], chosen: str | None, expected: BringList | ListChoiceProblem
) -> None:
    assert choose_list(lists, chosen) == expected


def test_an_id_wins_over_a_name() -> None:
    named_like_an_id = BringList(id="other", name="list-home")
    assert choose_list([named_like_an_id, HOME], "list-home") == HOME
