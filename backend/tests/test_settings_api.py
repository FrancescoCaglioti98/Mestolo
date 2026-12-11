"""Settings API (``GET``/``PATCH /api/settings``, docs/API.md "Impostazioni")."""

import pytest
from fastapi.testclient import TestClient

from app.domain.limits import MAX_SERVINGS

DEFAULTS = {"household_size": 1, "language": "it", "bring_list": None, "bring_available": False}


def test_defaults_before_any_change(client: TestClient) -> None:
    response = client.get("/api/settings")
    assert response.status_code == 200
    assert response.json() == DEFAULTS


def test_patch_changes_only_the_given_keys_and_persists(client: TestClient) -> None:
    response = client.patch("/api/settings", json={"household_size": 3})
    assert response.status_code == 200
    assert response.json() == {**DEFAULTS, "household_size": 3}

    response = client.patch("/api/settings", json={"language": "en"})
    assert response.json() == {**DEFAULTS, "household_size": 3, "language": "en"}

    assert client.get("/api/settings").json() == {**DEFAULTS, "household_size": 3, "language": "en"}


def test_bring_list_is_trimmed_and_an_empty_name_clears_it(client: TestClient) -> None:
    def bring_list(value: str | None) -> object:
        return client.patch("/api/settings", json={"bring_list": value}).json()["bring_list"]

    assert bring_list("  Casa  ") == "Casa"
    assert bring_list("   ") is None
    bring_list("Casa")
    assert bring_list(None) is None


@pytest.mark.parametrize(
    ("body", "key"),
    [
        ({"household_size": 0}, "household_size"),
        ({"household_size": MAX_SERVINGS + 1}, "household_size"),
        ({"household_size": None}, "household_size"),
        ({"language": "fr"}, "language"),
    ],
    ids=["household_size=0", "household_size>max", "household_size=null", "language=fr"],
)
def test_values_out_of_the_domain_are_a_coded_error_and_nothing_changes(
    client: TestClient, body: dict[str, object], key: str
) -> None:
    client.patch("/api/settings", json={"household_size": 2})
    response = client.patch("/api/settings", json={**body, "bring_list": "Casa"})
    assert response.status_code == 400
    assert response.json() == {"detail": {"code": "invalid_setting", "params": {"key": key}}}
    assert client.get("/api/settings").json() == {**DEFAULTS, "household_size": 2}


def test_the_maximum_household_size_is_accepted(client: TestClient) -> None:
    response = client.patch("/api/settings", json={"household_size": MAX_SERVINGS})
    assert response.status_code == 200
    assert response.json()["household_size"] == MAX_SERVINGS


@pytest.mark.parametrize(
    "body",
    [{"allergies": ["milk"]}, {"bring_available": True}, {"household_size": "tre"}],
    ids=["unknown key", "read-only key", "wrong type"],
)
def test_unknown_keys_and_wrong_types_are_validation_errors(
    client: TestClient, body: dict[str, object]
) -> None:
    response = client.patch("/api/settings", json=body)
    assert response.status_code == 422
    assert client.get("/api/settings").json() == DEFAULTS


@pytest.mark.parametrize(
    ("email", "password", "available"),
    [("me@example.com", "secret-pw", True), ("me@example.com", "", False), ("", "pw", False)],
    ids=["both set", "no password", "no email"],
)
def test_bring_available_says_only_whether_both_credentials_are_set(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    email: str,
    password: str,
    available: bool,
) -> None:
    monkeypatch.setenv("BRING_EMAIL", email)
    monkeypatch.setenv("BRING_PASSWORD", password)
    response = client.get("/api/settings")
    assert response.json()["bring_available"] is available
    # The credentials never appear in the answer (CLAUDE.md, secrets).
    assert "me@example.com" not in response.text
    assert "secret-pw" not in response.text
    patched = client.patch("/api/settings", json={"bring_list": "Casa"})
    assert patched.json()["bring_available"] is available
    assert "secret-pw" not in patched.text
