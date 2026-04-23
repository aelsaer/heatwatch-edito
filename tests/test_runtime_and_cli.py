from __future__ import annotations

import sys

import pytest

from heatwatch import cli
from heatwatch.runtime import resolve_process_runtime, resolve_service_runtime


def test_resolve_service_runtime_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HEATWATCH_OUTPUT_DIR", "heatwatch-output")
    monkeypatch.setenv("HEATWATCH_HOST", "127.0.0.1")
    monkeypatch.setenv("HEATWATCH_PORT", "9000")
    monkeypatch.setenv("HEATWATCH_LOG_LEVEL", "WARNING")

    runtime = resolve_service_runtime(
        output_dir=None,
        host=None,
        port=None,
        log_level=None,
    )

    assert runtime.output_dir == "heatwatch-output"
    assert runtime.host == "127.0.0.1"
    assert runtime.port == 9000
    assert runtime.log_level == "warning"


def test_resolve_process_runtime_cli_overrides_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HEATWATCH_PIPELINE_CONFIG", "config/from-env.yaml")
    monkeypatch.setenv("HEATWATCH_OUTPUT_DIR", "env-output")
    monkeypatch.setenv("HEATWATCH_SOURCE_NAME", "env-source")

    runtime = resolve_process_runtime(
        pipeline_config="config/from-cli.yaml",
        output_dir="cli-output",
        source_name="cli-source",
    )

    assert runtime.pipeline_config == "config/from-cli.yaml"
    assert runtime.output_dir_override == "cli-output"
    assert runtime.source_name_override == "cli-source"


def test_cli_serve_uses_env_only_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}
    app_marker = object()

    def fake_create_app(output_dir: str) -> object:
        captured["output_dir"] = output_dir
        return app_marker

    def fake_run(app: object, *, host: str, port: int, log_level: str) -> None:
        captured["app"] = app
        captured["host"] = host
        captured["port"] = port
        captured["log_level"] = log_level

    monkeypatch.setenv("HEATWATCH_OUTPUT_DIR", "service-output")
    monkeypatch.setenv("HEATWATCH_HOST", "127.0.0.1")
    monkeypatch.setenv("HEATWATCH_PORT", "8010")
    monkeypatch.setenv("HEATWATCH_LOG_LEVEL", "DEBUG")
    monkeypatch.setattr(cli, "create_app", fake_create_app)
    monkeypatch.setattr(cli.uvicorn, "run", fake_run)
    monkeypatch.setattr(sys, "argv", ["heatwatch", "serve"])

    cli.main()

    assert captured["output_dir"] == "service-output"
    assert captured["app"] is app_marker
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 8010
    assert captured["log_level"] == "debug"
