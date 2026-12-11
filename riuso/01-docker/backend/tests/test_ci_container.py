"""``scripts/ci_container.py`` (``make ci``, T02): steps, cleanup on every failure, safety.

Docker is never called here: the commands go to a fake runner that records them. The
only real servers listen on 127.0.0.1 on ports chosen by the OS (port 0).
"""

import io
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import ci_container
import pytest
from ci_container import Config, ContainerCheck
from flowlib import FixtureServer

ROOT = Path(__file__).resolve().parents[2]


def _config(**overrides: object) -> Config:
    values: dict[str, object] = {
        "image": "mestolo-ci-test:latest",
        "project": "mestolo-ci-test",
        "port": 18999,
        "fixture_bind": "127.0.0.1",
        "wait": 120,
        "flow_wait": 60,
        "keep_image": False,
    }
    values.update(overrides)
    return Config(**values)  # type: ignore[arg-type]


def _kind(cfg: Config, cmd: Sequence[str]) -> str:
    """Short name of a command: inspect, rmi, flow_check or the compose verb."""
    cmd = list(cmd)
    if cmd[:3] == ["docker", "image", "inspect"]:
        return "inspect"
    if cmd[:3] == ["docker", "image", "rm"]:
        return "rmi"
    if cmd[0] == sys.executable and cmd[1].endswith("flow_check"):
        return "flow_check"
    prefix = ci_container.compose(cfg)
    assert cmd[: len(prefix)] == prefix, f"unexpected command {cmd}"
    return cmd[len(prefix)]


class FakeRunner:
    """Records the commands; ``results`` maps a command kind to an exit code or a callable."""

    def __init__(self, cfg: Config, results: dict[str, int | Callable[[], int]] | None = None):
        self.cfg = cfg
        self.results = results or {}
        self.commands: list[list[str]] = []

    def __call__(self, cmd: Sequence[str]) -> int:
        self.commands.append(list(cmd))
        result = self.results.get(_kind(self.cfg, cmd), 0)
        return result() if callable(result) else result

    @property
    def kinds(self) -> list[str]:
        return [_kind(self.cfg, c) for c in self.commands]


def _run(cfg: Config, runner: FakeRunner, *, port_free: bool = True) -> tuple[int, str]:
    out = io.StringIO()
    check = ContainerCheck(cfg, runner, out, port_free=lambda port: port_free)
    return check.execute(), out.getvalue()


def test_success_runs_every_step_then_removes_container_volume_and_image() -> None:
    cfg = _config()
    runner = FakeRunner(cfg)
    code, out = _run(cfg, runner)
    assert code == 0
    assert runner.kinds == ["inspect", "down", "up", "exec", "flow_check", "down", "rmi"]
    up = runner.commands[2]
    assert up[-6:] == ["--no-build", "--pull", "never", "--wait", "--wait-timeout", "120"]
    down = runner.commands[-2]
    assert "--volumes" in down and "--remove-orphans" in down
    assert runner.commands[-1] == ["docker", "image", "rm", "--force", cfg.image]
    assert out.rstrip().endswith("ok")


def test_flow_check_targets_the_container_port_and_reaches_fixtures_via_host() -> None:
    cfg = _config(port=18777, fixture_bind="0.0.0.0", flow_wait=30)
    runner = FakeRunner(cfg)
    assert _run(cfg, runner)[0] == 0
    flow = next(c for c in runner.commands if _kind(cfg, c) == "flow_check")
    assert flow[2:] == [
        "--base-url",
        "http://127.0.0.1:18777",
        "--wait",
        "30",
        "--fixture-host",
        "host.docker.internal",
        "--fixture-bind",
        "0.0.0.0",
    ]
    probe = next(c for c in runner.commands if _kind(cfg, c) == "exec")
    assert probe[-4:-1] == ["mestolo", "python", "-c"]
    assert "http://host.docker.internal:" in probe[-1]


def test_failed_flow_check_shows_logs_and_still_cleans_up() -> None:
    cfg = _config()
    runner = FakeRunner(cfg, {"flow_check": 1})
    code, out = _run(cfg, runner)
    assert code == 1
    assert runner.kinds[-3:] == ["logs", "down", "rmi"]
    assert "ERRORE: flow_check contro il container: uscita 1" in out
    assert out.rstrip().endswith("FALLITO")


def test_unhealthy_container_stops_before_flow_check_and_cleans_up() -> None:
    cfg = _config()
    runner = FakeRunner(cfg, {"up": 1})
    code, _ = _run(cfg, runner)
    assert code == 1
    assert runner.kinds == ["inspect", "down", "up", "logs", "down", "rmi"]


def test_container_not_reaching_fixtures_fails_and_cleans_up() -> None:
    cfg = _config()
    runner = FakeRunner(cfg, {"exec": 1})
    code, out = _run(cfg, runner)
    assert code == 1
    assert "flow_check" not in runner.kinds
    assert runner.kinds[-3:] == ["logs", "down", "rmi"]
    assert "MESTOLO_CI_FIXTURE_BIND=0.0.0.0" in out


def test_interrupt_during_flow_check_still_removes_everything() -> None:
    cfg = _config()

    def interrupted() -> int:
        raise KeyboardInterrupt

    runner = FakeRunner(cfg, {"flow_check": interrupted})
    with pytest.raises(KeyboardInterrupt):
        _run(cfg, runner)
    assert runner.kinds[-3:] == ["logs", "down", "rmi"]


def test_failed_cleanup_makes_the_run_fail() -> None:
    cfg = _config()
    calls = {"down": 0}

    def down() -> int:
        calls["down"] += 1
        return 0 if calls["down"] == 1 else 1  # leftovers ok, final cleanup fails

    runner = FakeRunner(cfg, {"down": down})
    code, out = _run(cfg, runner)
    assert code == 1
    assert "down -v` è fallito" in out


def test_busy_port_never_starts_a_container() -> None:
    cfg = _config()
    runner = FakeRunner(cfg)
    code, out = _run(cfg, runner, port_free=False)
    assert code == 1
    assert runner.kinds == ["inspect", "rmi"]
    assert "la porta 18999 è occupata" in out and "MESTOLO_HOST_PORT" in out


def test_missing_image_starts_nothing_and_removes_nothing() -> None:
    cfg = _config()
    runner = FakeRunner(cfg, {"inspect": 1})
    code, out = _run(cfg, runner)
    assert code == 1
    assert runner.kinds == ["inspect"]
    assert "make build" in out


def test_keep_image() -> None:
    cfg = _config(keep_image=True)
    runner = FakeRunner(cfg)
    assert _run(cfg, runner)[0] == 0
    assert "rmi" not in runner.kinds


def test_compose_commands_touch_only_the_ci_project_and_ignore_dotenv() -> None:
    cfg = _config(project="mestolo-t99-ci")
    cmd = ci_container.compose(cfg, "ps")
    assert cmd[:2] == ["docker", "compose"]
    assert cmd[cmd.index("-p") + 1] == "mestolo-t99-ci"
    assert cmd[cmd.index("--env-file") + 1] == os.devnull
    files = [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "-f"]
    assert files == [str(ROOT / "docker-compose.yml"), str(ROOT / "docker" / "compose.ci.yml")]
    assert all(Path(f).is_file() for f in files)
    env = ci_container.compose_env(cfg)
    assert env["MESTOLO_IMAGE"] == cfg.image
    assert env["MESTOLO_HOST_PORT"] == str(cfg.port)


@pytest.mark.parametrize("project", ["web", "ci-mestolo", "Mestolo", "mestolo ci", ""])
def test_project_must_be_a_mestolo_project(project: str) -> None:
    with pytest.raises(SystemExit):
        ci_container.parse_args(["--image", "x", "--project", project, "--port", "18999"])


@pytest.mark.parametrize("port", ["0", "65536", "abc", "-1"])
def test_port_must_be_valid(port: str) -> None:
    with pytest.raises(SystemExit):
        ci_container.parse_args(["--image", "x", "--project", "mestolo-ci", "--port", port])


def test_parse_args_defaults() -> None:
    cfg = ci_container.parse_args(
        ["--image", "mestolo-ci:latest", "--project", "mestolo-ci", "--port", "18404"]
    )
    assert cfg == Config(
        image="mestolo-ci:latest",
        project="mestolo-ci",
        port=18404,
        fixture_bind="127.0.0.1",
        wait=120,
        flow_wait=60,
        keep_image=False,
    )


def test_port_is_free_detects_a_listener() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        assert not ci_container.port_is_free(port)
    assert ci_container.port_is_free(port)


def test_probe_script_fetches_fixture_page_ignoring_proxies() -> None:
    """The script run inside the container, here run on the host against a real server."""
    fixtures = FixtureServer(bind="127.0.0.1", host="127.0.0.1", port=0)
    try:
        url = fixtures.url(ci_container.PROBE_PAGE)
        # A proxy that does not exist: the probe must not use it (the container has one).
        env = {**os.environ, "HTTP_PROXY": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9"}
        ok = subprocess.run(
            [sys.executable, "-c", ci_container.probe_script(url)], env=env, check=False
        )
        missing = subprocess.run(
            [sys.executable, "-c", ci_container.probe_script(url + ".missing")],
            env=env,
            capture_output=True,
            check=False,
        )
    finally:
        fixtures.close()
    assert ok.returncode == 0
    assert missing.returncode != 0


def test_sigterm_unwinds_like_ctrl_c() -> None:
    previous = signal.getsignal(signal.SIGTERM)
    with pytest.raises(KeyboardInterrupt), ci_container.sigterm_as_exit():
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(5)  # the handler interrupts this at once
    assert signal.getsignal(signal.SIGTERM) is previous


def _make_dry_run(*targets: str, **env: str) -> str:
    result = subprocess.run(
        ["make", "--no-print-directory", "-n", *targets],
        cwd=ROOT,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def test_make_ci_container_takes_port_image_and_project_from_the_environment() -> None:
    out = _make_dry_run(
        "ci-container",
        MESTOLO_HOST_PORT="18123",
        MESTOLO_CI_IMAGE="mestolo-x:1",
        MESTOLO_CI_PROJECT="mestolo-x",
        MESTOLO_CI_FIXTURE_BIND="0.0.0.0",
        MESTOLO_CI_KEEP_IMAGE="",
    )
    assert "scripts/ci_container.py --image mestolo-x:1 --project mestolo-x" in out
    assert "--port 18123 --fixture-bind 0.0.0.0" in out
    assert "--keep-image" not in out
    kept = _make_dry_run("ci-container", MESTOLO_HOST_PORT="18123", MESTOLO_CI_KEEP_IMAGE="1")
    assert "--keep-image" in kept


WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


@pytest.mark.skipif(
    not WORKFLOW.exists(),
    reason="T02: l'ambiente degli agenti ha negato la creazione di .github/workflows/ci.yml; "
    "il contenuto pronto è in docs/pr/T02.md (va creato dal proprietario)",
)
def test_github_workflow_only_calls_make_ci_and_uploads_screenshots() -> None:
    workflow = WORKFLOW.read_text()
    runs = [line.strip() for line in workflow.splitlines() if line.strip().startswith("run:")]
    assert "run: make ci" in runs
    assert "actions/upload-artifact@" in workflow
    assert "frontend/screenshots/" in workflow
    assert "if: always()" in workflow
    assert "MESTOLO_CI_FIXTURE_BIND: 0.0.0.0" in workflow
