"""One search for every way a name is written."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys

import pytest

from repowise.core.analysis.spellings import (
    name_words,
    search_command,
    shell_word,
    spelling_pattern,
    without_left_out,
)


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


def _shells() -> list[list[str] | None]:
    """bash and PowerShell, as far as they are here; ``None`` is the system's own shell."""
    bash = shutil.which("bash")
    if sys.platform == "win32":  # the other bash there is a Linux machine
        git = subprocess.run(["git", "--exec-path"], capture_output=True, text=True).stdout
        bash = shutil.which("bash", path=f"{git.strip()}/../../../bin")
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    found: list[list[str] | None] = [None]
    found += [[bash, "-c"]] if bash else []
    return found + ([[powershell, "-NoProfile", "-Command"]] if powershell else [])


@pytest.fixture(params=_shells(), ids=lambda s: f"{len(s)}-words" if s else "system")
def printed(request, tmp_path):
    """Run a command line as written in one shell, over tracked files of one *text*."""

    def _printed(command: str, files: list[str], text: str) -> list[str]:
        for path in files:
            (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / path).write_text(text, encoding="utf-8")
        for args in (["init", "-q"], ["add", "-f", "."]):
            subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
        line = [*request.param, command] if request.param else command
        found = subprocess.run(
            line, shell=not request.param, cwd=tmp_path, capture_output=True, text=True
        )
        assert found.stderr == ""
        return [row.split(":")[0] for row in found.stdout.splitlines()]

    return _printed


@pytest.mark.parametrize(
    "command",
    [
        search_command("client[-_ ]?id"),
        f"git grep -nF -e {shell_word('CLIENT_ID = <a b>')}{without_left_out()}",
    ],
)
def test_a_command_finds_all_but_the_usual_secret_files(printed, command) -> None:
    secret = [".env", "a/.ENV.local", ".envrc", "b/Prod.Env", "tls.pem", "c/TLS.Pem", "d/A.KEY", "x.key"]
    found = ["a b.md", "src/secret.test.json", "src/service/customer/account.json"]

    assert printed(command, [*secret, *found], "send\nCLIENT_ID = <a b>\n") == found


@pytest.mark.parametrize(
    ("text", "word"),
    [("check", "check"), ("my file", '"my file"'), ("a && b", '"a && b"')]
    + [(text, None) for text in ('a"b', "$a", "a`b", "%a%", "a\\", "a!b", "a\u201cb", "a\nb", "")],
)
def test_a_name_no_shell_reads_is_one_argument(text: str, word: str | None) -> None:
    assert shell_word(text) == word
