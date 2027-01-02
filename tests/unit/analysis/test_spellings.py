"""One search for every way a name is written."""

from __future__ import annotations

import re
import subprocess

import pytest

from repowise.core.analysis.spellings import name_words, search_command, spelling_pattern


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("client_id", ["client", "id"]),
        ("ClientID", ["client", "id"]),
        ("X-Client-ID", ["x", "client", "id"]),
        ("XMLHttpRequest", ["xml", "http", "request"]),
        ("__init_subclass__", ["init", "subclass"]),
        ("oauth2Token", ["oauth", "2", "token"]),
        ("traverser", ["traverser"]),
        ("", []),
    ],
)
def test_a_name_splits_into_its_words(name: str, words: list[str]) -> None:
    assert name_words(name) == words


@pytest.mark.parametrize("name", ["client_id", "clientId", "CLIENT_ID", "client-ID"])
def test_any_spelling_of_a_name_finds_all_the_others(name: str) -> None:
    pattern = spelling_pattern(name)
    assert pattern == "client[-_ ]?id"
    for written in ("client-ID", "X-Client-ID", "clientId", "CLIENT_ID", "the client id"):
        assert re.search(pattern, written, re.IGNORECASE), written


@pytest.mark.parametrize("name", ["traverser", "a_b_c", "is_ok", "größen_wert", "", "$", "=="])
def test_a_name_without_other_spellings_gives_no_pattern(name: str) -> None:
    assert spelling_pattern(name) is None


def test_the_command_is_one_shell_argument_that_git_reads(tmp_path) -> None:
    command = search_command(spelling_pattern("TEST_API_KEY"))
    assert command == "git grep -niE 'test[-_ ]?api[-_ ]?key'"

    (tmp_path / "a.md").write_text("send test-api-key\nsend a key\n", encoding="utf-8")
    for args in (["init", "-q"], ["add", "a.md"]):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    found = subprocess.run(
        ["git", "grep", "-niE", command.split("'")[1]], cwd=tmp_path, capture_output=True, text=True
    )
    assert found.stdout == "a.md:1:send test-api-key\n"
