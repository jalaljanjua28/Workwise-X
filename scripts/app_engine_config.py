#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _run(command: list[str]) -> str:
    completed = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError((completed.stderr or completed.stdout or "Command failed").strip())
    return completed.stdout.strip()


def _latest_version(project: str, service: str) -> str:
    return _run(
        [
            "gcloud",
            "app",
            "versions",
            "list",
            f"--project={project}",
            f"--service={service}",
            "--sort-by=~version.createTime",
            "--limit=1",
            "--format=value(id)",
        ]
    )


def _current_settings(project: str, service: str) -> dict[str, Any]:
    version = _latest_version(project, service)
    if not version:
        return {
            "deployed": False,
            "version": "",
            "service_account": "",
            "max_instances": 3,
            "env": {},
        }
    payload = json.loads(
        _run(
            [
                "gcloud",
                "app",
                "versions",
                "describe",
                version,
                f"--project={project}",
                f"--service={service}",
                "--format=json",
            ]
        )
    )
    automatic_scaling = payload.get("automaticScaling") or {}
    max_instances = (
        automatic_scaling.get("maxTotalInstances")
        or automatic_scaling.get("maxNumInstances")
        or automatic_scaling.get("maxInstances")
        or 3
    )
    return {
        "deployed": True,
        "version": version,
        "service_account": payload.get("serviceAccount") or payload.get("serviceAccountEmail") or "",
        "max_instances": int(max_instances),
        "env": payload.get("envVariables") or {},
    }


def _yaml_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _render(output: Path, service_account: str, max_instances: int, env_payload: dict[str, str]) -> None:
    lines = [
        "runtime: custom",
        "env: flex",
        "service: default",
        "",
        "automatic_scaling:",
        "  min_num_instances: 1",
        f"  max_num_instances: {max_instances}",
        "",
        "resources:",
        "  cpu: 1",
        "  memory_gb: 1",
        "  disk_size_gb: 10",
        "",
        f"service_account: {_yaml_quote(service_account)}",
        "env_variables:",
    ]
    for key in sorted(env_payload):
        lines.append(f"  {key}: {_yaml_quote(str(env_payload[key]))}")
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Read or render WorkWise-X App Engine configuration.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    current_parser = subparsers.add_parser("current")
    current_parser.add_argument("--project", required=True)
    current_parser.add_argument("--service", default="default")

    shell_env_parser = subparsers.add_parser("shell-env")
    shell_env_parser.add_argument("--project", required=True)
    shell_env_parser.add_argument("--service", default="default")

    render_parser = subparsers.add_parser("render")
    render_parser.add_argument("--output", required=True)
    render_parser.add_argument("--service-account", required=True)
    render_parser.add_argument("--max-instances", type=int, required=True)
    render_parser.add_argument("--env-json", required=True)

    args = parser.parse_args()
    if args.command == "render":
        env_payload = json.loads(Path(args.env_json).read_text(encoding="utf-8"))
        _render(Path(args.output), args.service_account, args.max_instances, env_payload)
        return

    settings = _current_settings(args.project, args.service)
    if args.command == "current":
        json.dump(settings, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return

    print(f"export CURRENT_APP_ENGINE_DEPLOYED={shlex.quote('true' if settings['deployed'] else 'false')}")
    print(f"export MAX_INSTANCES={shlex.quote(str(settings['max_instances']))}")
    print(f"export APP_ENGINE_SERVICE_ACCOUNT={shlex.quote(settings['service_account'])}")
    for key, value in sorted(settings["env"].items()):
        print(f"export {key}={shlex.quote(str(value))}")


if __name__ == "__main__":
    main()
