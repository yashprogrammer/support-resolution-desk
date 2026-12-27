"""Run every service on this laptop.  `uv run --project backend python scripts/dev.py [--fake]`"""
import os
import pathlib
import signal
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
SERVICES = [["desk.tools.app", "tools"], ["desk.tools.app", "payments"], ["desk.agents.courier"], ["desk.agents.refund"],
            ["desk.api"], ["desk.worker"], ["desk.worker"]]


def environment(fake: bool) -> dict:
    env = dict(os.environ)
    if (ROOT / ".env").exists() and not fake:
        for line in (ROOT / ".env").read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                env.setdefault(key.strip(), value.strip())
    if fake:
        env.update(MODEL_MODE="fake", PAYMENTS_MODE="fake")
        for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "GUARDRAIL_ID"):
            env.pop(name, None)
    return env


def main() -> None:
    env = environment("--fake" in sys.argv)
    subprocess.run(["docker", "compose", "up", "-d", "--wait"], cwd=ROOT, check=True)
    subprocess.run([sys.executable, "-m", "desk.seed"], env=env, check=True)
    running = [subprocess.Popen([sys.executable, "-m", *service], env=env) for service in SERVICES]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        while all(p.poll() is None for p in running):
            time.sleep(1)
        print("a service stopped; shutting the rest down", file=sys.stderr)
    except KeyboardInterrupt:
        pass
    finally:
        for p in running:
            p.terminate()


if __name__ == "__main__":
    main()
