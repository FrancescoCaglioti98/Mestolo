#!/usr/bin/env python3
"""``flow_check`` against the container just built (last step of ``make ci``, T02).

Standard library only. With the image already built (``make build``) it:

1. checks that the host port is free and the image exists;
2. removes leftovers of an interrupted run of the **same** Compose project;
3. starts the container with ``docker-compose.yml`` + ``docker/compose.ci.yml`` (named
   volume, no ``.env``, outgoing HTTP to a dead proxy) and waits until it is healthy;
4. checks that the container reaches the fixture pages served from the host
   (``host.docker.internal``), as ``flow_check`` will need for the import steps;
5. runs ``scripts/flow_check`` on ``http://127.0.0.1:<port>``;
6. **always** (success, failure, Ctrl-C, SIGTERM) prints the container logs if something
   failed, then removes container, network and volume (``down -v``) and, unless
   ``--keep-image``, the image.

It only ever touches the Compose project given with ``--project``, whose name must start
with ``mestolo``: other containers on the machine are never stopped or removed.

Example: ``python3 scripts/ci_container.py --image mestolo-ci:latest --project mestolo-ci
--port 18404`` (``make ci-container`` passes the values of the environment variables).
"""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import signal
import socket
import subprocess
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import FrameType
from typing import TextIO

ROOT = Path(__file__).resolve().parent.parent
FLOW_CHECK_DIR = ROOT / "scripts" / "flow_check"
COMPOSE_FILES = (ROOT / "docker-compose.yml", ROOT / "docker" / "compose.ci.yml")
SERVICE = "mestolo"
# The container reaches the host (and the fixture server of flow_check) with this name;
# docker/compose.ci.yml defines it on Linux too.
FIXTURE_HOST = "host.docker.internal"
PROBE_PAGE = "example-recipe.html"
PROJECT_RE = re.compile(r"^mestolo[a-z0-9_-]*$")

sys.path.insert(0, str(FLOW_CHECK_DIR))

from flowlib import CheckFailed, FixtureServer  # noqa: E402  (sibling folder, standard library only)

Runner = Callable[[Sequence[str]], int]


class CiError(Exception):
    """A step failed: the message says which one and what to do."""


@dataclass(frozen=True)
class Config:
    image: str
    project: str
    port: int
    fixture_bind: str
    wait: int
    flow_wait: int
    keep_image: bool


def compose(cfg: Config, *args: str) -> list[str]:
    """A ``docker compose`` command on the CI project only (never on other projects)."""
    files = [arg for path in COMPOSE_FILES for arg in ("-f", str(path))]
    # --env-file /dev/null: the developer's .env never reaches the interpolation either.
    return [
        "docker",
        "compose",
        "--project-directory",
        str(ROOT),
        "--env-file",
        os.devnull,
        "-p",
        cfg.project,
        *files,
        *args,
    ]


def compose_env(cfg: Config) -> dict[str, str]:
    """Variables read by docker-compose.yml: image tag and host port."""
    env = dict(os.environ)
    env["MESTOLO_IMAGE"] = cfg.image
    env["MESTOLO_HOST_PORT"] = str(cfg.port)
    return env


def port_is_free(port: int) -> bool:
    """True if nothing listens on ``port`` and it can be bound on every address."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # SO_REUSEADDR: connections of a previous run in TIME_WAIT do not count as busy;
        # a socket listening on the port still does.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True


def probe_script(url: str) -> str:
    """Python run inside the container: fetch ``url`` without any proxy."""
    return (
        "import sys, urllib.request\n"
        "opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))\n"
        f"sys.exit(0 if opener.open({url!r}, timeout=10).status == 200 else 1)\n"
    )


class ContainerCheck:
    """The steps of the module docstring; ``run`` executes a command and returns its code."""

    def __init__(
        self,
        cfg: Config,
        run: Runner,
        out: TextIO,
        *,
        port_free: Callable[[int], bool] = port_is_free,
        fixtures: FixtureServer | None = None,
    ) -> None:
        self.cfg, self.run, self.out, self.port_free = cfg, run, out, port_free
        self.fixtures = fixtures or FixtureServer(bind=cfg.fixture_bind, host=FIXTURE_HOST, port=0)

    def say(self, message: str) -> None:
        print(f"==> [ci-container] {message}", file=self.out, flush=True)

    def step(self, title: str, cmd: Sequence[str], hint: str) -> None:
        self.say(title)
        code = self.run(cmd)
        if code != 0:
            raise CiError(f"{title}: uscita {code}. {hint}")

    def down_cmd(self) -> list[str]:
        """Remove the project's container, network and volume (only this project)."""
        return compose(self.cfg, "down", "--volumes", "--remove-orphans", "--timeout", "10")

    def execute(self) -> int:
        """0 if every step passed; 1 otherwise. Cleanup always runs."""
        cfg = self.cfg
        failed = True
        image_found = started = False
        try:
            self.step(
                f"immagine {cfg.image}",
                ["docker", "image", "inspect", "--format", "{{.Id}}", cfg.image],
                "Costruiscila prima con `make build MESTOLO_IMAGE=<tag>`.",
            )
            image_found = True
            if not self.port_free(cfg.port):
                raise CiError(
                    f"la porta {cfg.port} è occupata: scegli una porta libera con "
                    "MESTOLO_HOST_PORT=<porta>."
                )
            self.say(f"pulizia di eventuali resti del progetto {cfg.project}")
            self.run(self.down_cmd())
            started = True
            self.step(
                f"avvio del container (progetto {cfg.project}, porta {cfg.port})",
                compose(
                    cfg,
                    "up",
                    "--detach",
                    "--no-build",
                    "--pull",
                    "never",
                    "--wait",
                    "--wait-timeout",
                    str(cfg.wait),
                ),
                "Il container non è diventato healthy: vedi i log qui sotto.",
            )
            try:
                url = self.fixtures.url(PROBE_PAGE)
            except (OSError, CheckFailed) as exc:
                raise CiError(
                    f"server delle fixture su {cfg.fixture_bind} non avviato: {exc}"
                ) from exc
            self.step(
                f"il container raggiunge le pagine fixture ({url})",
                compose(cfg, "exec", "-T", SERVICE, "python", "-c", probe_script(url)),
                "Su Linux serve MESTOLO_CI_FIXTURE_BIND=0.0.0.0 (il container arriva "
                "dal bridge di Docker, non da 127.0.0.1).",
            )
            self.fixtures.close()  # flow_check starts its own fixture server
            self.step(
                "flow_check contro il container",
                [
                    sys.executable,
                    str(FLOW_CHECK_DIR),
                    "--base-url",
                    f"http://127.0.0.1:{cfg.port}",
                    "--wait",
                    str(cfg.flow_wait),
                    "--fixture-host",
                    FIXTURE_HOST,
                    "--fixture-bind",
                    cfg.fixture_bind,
                ],
                "Vedi l'esito dei passi sopra e i log del container qui sotto.",
            )
            failed = False
        except CiError as exc:
            self.say(f"ERRORE: {exc}")
        finally:
            self.fixtures.close()
            if started:
                if failed:
                    self.say("log del container")
                    self.run(compose(cfg, "logs", "--no-color", "--timestamps", "--tail", "300"))
                self.say("rimozione di container, rete e volume")
                if self.run(self.down_cmd()) != 0:
                    self.say(f"ATTENZIONE: `docker compose -p {cfg.project} down -v` è fallito")
                    failed = True
            if image_found and not cfg.keep_image:
                self.say(f"rimozione dell'immagine {cfg.image}")
                self.run(["docker", "image", "rm", "--force", cfg.image])
        self.say("ok" if not failed else "FALLITO")
        return 1 if failed else 0


def subprocess_runner(env: dict[str, str]) -> Runner:
    def run(cmd: Sequence[str]) -> int:
        return subprocess.run(list(cmd), env=env, cwd=ROOT, check=False).returncode

    return run


@contextlib.contextmanager
def sigterm_as_exit() -> Iterator[None]:
    """SIGTERM (e.g. a cancelled CI job) unwinds like Ctrl-C, so cleanup still runs."""

    def handler(signum: int, frame: FrameType | None) -> None:
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def _port(value: str) -> int:
    if not value.isdigit() or not 0 < int(value) < 65536:
        raise argparse.ArgumentTypeError(f"non è una porta TCP: {value!r}")
    return int(value)


def _project(value: str) -> str:
    if not PROJECT_RE.match(value):
        raise argparse.ArgumentTypeError(
            f"il progetto Compose deve iniziare con 'mestolo' (minuscole, cifre, - e _): {value!r}"
        )
    return value


def parse_args(argv: Sequence[str]) -> Config:
    parser = argparse.ArgumentParser(
        prog="ci_container", description="flow_check contro il container appena costruito."
    )
    parser.add_argument("--image", required=True, help="tag dell'immagine già costruita")
    parser.add_argument("--project", required=True, type=_project, help="progetto Compose")
    parser.add_argument("--port", required=True, type=_port, help="porta host del container")
    parser.add_argument(
        "--fixture-bind",
        default="127.0.0.1",
        help="indirizzo del server delle fixture sull'host (Linux: 0.0.0.0)",
    )
    parser.add_argument("--wait", type=int, default=120, help="attesa massima dell'healthcheck (s)")
    parser.add_argument("--flow-wait", type=int, default=60, help="--wait passato a flow_check (s)")
    parser.add_argument(
        "--keep-image", action="store_true", help="non rimuovere l'immagine alla fine"
    )
    args = parser.parse_args(list(argv))
    return Config(
        image=args.image,
        project=args.project,
        port=args.port,
        fixture_bind=args.fixture_bind,
        wait=args.wait,
        flow_wait=args.flow_wait,
        keep_image=args.keep_image,
    )


def main(argv: Sequence[str]) -> int:
    cfg = parse_args(argv)
    check = ContainerCheck(cfg, subprocess_runner(compose_env(cfg)), sys.stdout)
    with sigterm_as_exit():
        try:
            return check.execute()
        except KeyboardInterrupt:
            # execute() has already cleaned up in its `finally`.
            print("==> [ci-container] interrotto", file=sys.stderr)
            return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
