"""Foreground supervisor for bounded mounted-browser checks (no browser automation).

python tests/e2e/run_isolated.py --seconds 110
Runs API5517 + frontend3317, always tears down process trees and temporary files.
Requires the repository's existing frontend/node_modules; never copies .env files.
"""

import argparse
import asyncio
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import httpx
import uvicorn

from tests.e2e.isolated_app import app


async def run(seconds):
    repo = Path(__file__).resolve().parents[2]
    deps = repo.parent.parent / "MyRAG" / "frontend" / "node_modules"
    if not deps.is_dir():
        raise RuntimeError("Expected existing local frontend dependencies")
    # Keep frontend and dependencies on the same drive for Next's Windows path resolver.
    with tempfile.TemporaryDirectory(prefix="myrag-e2e-ui-", dir=repo.parent) as root:
        frontend = Path(root)
        for folder in ["src", "public"]:
            source = repo / "frontend" / folder
            if source.is_dir():
                shutil.copytree(source, frontend / folder)
        for filename in [
            "package.json",
            "next.config.ts",
            "tsconfig.json",
            "postcss.config.mjs",
            "next-env.d.ts",
        ]:
            source = repo / "frontend" / filename
            if source.is_file():
                shutil.copy2(source, frontend / filename)
        junction = frontend / "node_modules"
        linked = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(junction), str(deps)],
            capture_output=True,
            check=False,
        )
        if linked.returncode:
            raise RuntimeError("Could not create temporary dependency junction")
        env = {
            key: os.environ[key]
            for key in ["PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "COMSPEC", "PATHEXT"]
            if key in os.environ
        }
        env["INTERNAL_API_URL"] = "http://127.0.0.1:5517"
        env["NEXT_TELEMETRY_DISABLED"] = "1"
        log = tempfile.TemporaryFile(mode="w+")
        child = subprocess.Popen(
            [
                "node",
                str(junction / "next/dist/bin/next"),
                "dev",
                "--webpack",
                "--port",
                "3317",
                "--hostname",
                "127.0.0.1",
            ],
            cwd=frontend,
            env=env,
            stdout=log,
            stderr=log,
        )

        class ProbedServer(uvicorn.Server):
            async def startup(self, sockets=None):
                await super().startup(sockets=sockets)
                async with httpx.AsyncClient(trust_env=False, timeout=45) as client:
                    marker = await client.get("http://127.0.0.1:5517/api/fixture-marker")
                    assert marker.json()["isolated"] is True
                    print("Local API marker: isolated=true", flush=True)
                    try:
                        ui = await client.get("http://127.0.0.1:3317")
                        print(f"Local frontend status: {ui.status_code}", flush=True)
                    except httpx.HTTPError as exc:
                        print(f"Local frontend probe: {type(exc).__name__}", flush=True)

        server = ProbedServer(
            uvicorn.Config(app, host="127.0.0.1", port=5517, log_level="warning", access_log=False)
        )

        async def stop_at_deadline():
            await asyncio.sleep(seconds)
            server.should_exit = True

        timer = asyncio.create_task(stop_at_deadline())
        try:
            print(
                "Bounded isolated fixture API5517/UI3317 running; no default container", flush=True
            )
            await server.serve()
        finally:
            timer.cancel()
            subprocess.run(
                ["taskkill", "/PID", str(child.pid), "/T", "/F"], capture_output=True, check=False
            )
            child.wait(timeout=10)
            log.seek(0)
            output = log.read()
            print(output[-7000:])
            log.close()
            os.rmdir(junction)
            print("Foreground supervisor stopped; child process tree terminated", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=110)
    args = parser.parse_args()
    if not 10 <= args.seconds <= 150:
        raise SystemExit("Duration must be 10..150 seconds")
    asyncio.run(run(args.seconds))
