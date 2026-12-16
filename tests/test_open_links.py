"""Link commands use the normal gate. No browser, mail app or provider is run."""

import asyncio

import pytest

from freefall import instant
from freefall.commands import Command, Rejected, parse_line, quote
from freefall.safety.gate import SafetyGate
from test_brain import make
from test_instant import ack, client, send, until
from brain_host import as_brain_host


@pytest.fixture(autouse=True)
def _mac_brain(monkeypatch):
    # The gates in this file name macOS: the brain reads key names like a Mac
    # on every runner (tests/conftest.py).
    as_brain_host(monkeypatch, "macos")


@pytest.mark.parametrize(
    "request_text, address",
    [
        ("open example.com", "https://example.com"),
        ("Open github.com/trending", "https://github.com/trending"),
        ('please open "example.com/path?q=one&sort=two#top"', "https://example.com/path?q=one&sort=two#top"),
        ("open http://example.org:8080/a", "http://example.org:8080/a"),
        ("open https://example.org/a!", "https://example.org/a!"),
        ("open HTTPS://example.org", "HTTPS://example.org"),
        ("open example.org:8443/path", "https://example.org:8443/path"),
        (
            "open mailto:me@example.org?subject=Hi%20there&body=Hello",
            "mailto:me@example.org?subject=Hi%20there&body=Hello",
        ),
    ],
)
def test_instant_link_is_one_gated_command(request_text, address):
    lines = instant.plan(instant.match(request_text), 640, 400)
    assert lines == ["open " + quote(address)]
    command = parse_line(lines[0])
    assert isinstance(command, Command) and command.args["text"] == address
    assert SafetyGate(platform="macos").needs_risk_check(command)


@pytest.mark.parametrize("address", ["file:///tmp/test", "ftp://example.org", "custom:abc", "data:text/plain,hello"])
def test_unknown_scheme_never_falls_back_to_a_planner(address):
    cmd = parse_line("open " + quote(address))
    assert isinstance(cmd, Rejected) and "open_scheme_refused" in cmd.reason
    with pytest.raises(instant.InstantError, match="open_scheme_refused"):
        instant.plan(instant.match("open " + address), 640, 400)


@pytest.mark.parametrize(
    "address",
    [
        "https:///missing",
        "http://user@example.org",
        "https://example.org:99999",
        "https://example.org/%00",
        "https://example.org/%zz",
        "https://example.org/a b",
        "mailto://other@example.org",
        "mailto:a@example.org?attach=example",
        "mailto:a@example.org?subject=test%0D%0Aheader",
        "mailto:missing",
    ],
)
def test_malformed_link_is_rejected(address):
    assert isinstance(parse_line("open " + quote(address)), Rejected)


def test_app_folder_and_longer_tasks_keep_their_meaning():
    for name in ["Safari.app", "com.apple.Safari", "README.md", "Downloads", "~/example.com", "/tmp/example.org"]:
        assert instant.match("open " + name).text == name
    assert instant.match("open example.com and find the docs") is None


def test_url_is_not_compared_to_the_frontmost_app_name():
    brain, _, backend, _ = make('open "https://example.org"\ndone "opened"\n', dry_run=False, verify_done=False)
    brain.frontmost_app = lambda: "Safari"
    result = asyncio.run(brain.run("show the site"))
    assert result.timings[0].command == 'open "https://example.org"'
    assert result.timings[0].extra["verdict"] == "allow"
    assert brain._app_check() is None
    assert not backend.posted


def test_wire_opens_without_planner_and_refuses_unknown_scheme():
    async def run():
        async with client("dry-run", decider="local") as (ws, session):
            await send(ws, "input.text.append", text="open example.com")
            command = (await until(ws, "computer.commands"))["cmds"][0]
            assert command["line"] == 'open "https://example.com"' and command["mode"] == "dry-run"
            await ack(ws, command)
            await asyncio.wait_for(session.job, 2)
            await send(ws, "input.text.append", text="open custom:unknown")
            assert "open_scheme_refused" in (await until(ws, "error", code="instant"))["message"]
            await asyncio.wait_for(session.job, 2)

    asyncio.run(asyncio.wait_for(run(), 6))


def test_open_completes_on_ack_and_accepts_the_next_request():
    async def run():
        async with client("background", decider="local") as (ws, session):
            for text, destination in (
                ("请帮我打开 Gmail 邮箱。", "https://mail.google.com/"),
                ("帮我打开谷歌浏览器。", "Google Chrome"),
                ("open Gmail", "https://mail.google.com/"),
            ):
                await send(ws, "input.text.append", text=text)
                command = (await until(ws, "computer.commands"))["cmds"][0]
                assert command["line"] == "open " + quote(destination)
                assert command["mode"] == "background"
                await ack(ws, command)
                assert (await until(ws, "task.updated", state="done"))["title"] == text
                await asyncio.wait_for(session.job, 1)

    asyncio.run(asyncio.wait_for(run(), 6))


@pytest.mark.parametrize("request_text", ["请帮我打开 Gmail 邮箱。", "open example.com", "open Safari", "open Downloads"])
def test_drive_opens_through_the_ui_planner(monkeypatch, request_text):
    from freefall.brain.prompt import system_prompt

    prompt = system_prompt(platform="macos", app_client=True, drive=True, elements=True)
    assert "cmd+space opens Spotlight" in prompt and "browser address bar" in prompt
    assert 'open "Name"' not in prompt and "copy X Y W H" not in prompt and "press #N" not in prompt
    seen = []

    class Planner:
        name = "test:planner"
        timing = None

        async def stream(self, messages, *args, **kwargs):
            seen.append(messages[0].content)
            yield "press cmd+space\n"

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **kw: Planner())

    async def run():
        async with client("drive", decider="local") as (ws, session):
            await send(ws, "input.text.append", text=request_text)
            question = await until(ws, "confirm.request")
            await send(ws, "confirm.reply", confirm_id=question["confirm_id"], approved=True)
            command = (await until(ws, "computer.commands"))["cmds"][0]
            assert command["line"] == "press cmd+space" and command["mode"] == "drive"
            await ack(ws, command)
            assert "Mode: Drive" in seen[0]

    asyncio.run(asyncio.wait_for(run(), 6))


@pytest.mark.parametrize(
    "line, element_verb",
    [
        ('open "Safari"', None),
        ('open "https://example.com"', None),
        ("copy 0 0 20 20", None),
        ("press #1", "el_press"),
        ('type #1 "hello"', "el_type"),
        ("focus #1", "el_focus"),
    ],
)
def test_drive_wire_refuses_direct_actions_without_contacting_client(line, element_verb):
    from freefall.server.dispatch import DRIVE_INPUT_ONLY, WireSink

    async def run():
        async with client("drive", decider="local") as (_, session):
            # Element commands are already parsed into el_* before reaching the wire sink.
            cmd = Command(element_verb, {}, line) if element_verb else parse_line(line)
            assert isinstance(cmd, Command)
            result = await WireSink(session).execute(cmd, session.ring.newest())
            assert result.error == DRIVE_INPUT_ONLY and not result.injected

    asyncio.run(asyncio.wait_for(run(), 4))


@pytest.mark.parametrize("reply", ['say "No mouse tool available"', 'done "Opened"'])
def test_drive_open_is_not_complete_without_input(monkeypatch, reply):
    class Planner:
        name = "test:planner"
        timing = None

        async def stream(self, messages, *args, **kwargs):
            assert "not API function tools" in messages[0].content
            yield reply + "\n"

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **kw: Planner())

    async def run():
        async with client("drive", decider="local") as (ws, _):
            await send(ws, "input.text.append", text="打开Gmail")
            command = (await until(ws, "computer.commands"))["cmds"][0]
            assert command["line"] == reply
            await ack(ws, command)
            error = await until(ws, "error", code="stopped")
            assert "No mouse or keyboard action was executed" in error["message"]
            await until(ws, "task.updated", state="stopped")

    asyncio.run(asyncio.wait_for(run(), 6))
