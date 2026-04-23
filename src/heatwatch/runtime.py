from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from heatwatch.exceptions import ConfigurationError


class RuntimeEnvironment(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HEATWATCH_", extra="ignore")

    output_dir: str | None = None
    host: str | None = None
    port: int | None = None
    log_level: str | None = None
    pipeline_config: str | None = None
    base_href: str | None = None
    collection_id: str | None = None
    source_name: str | None = None
    api_base_url: str | None = None
    access_token: str | None = None


@dataclass(frozen=True, slots=True)
class ProcessRuntimeConfig:
    pipeline_config: str
    output_dir_override: str | None
    source_name_override: str | None


@dataclass(frozen=True, slots=True)
class ServiceRuntimeConfig:
    output_dir: str
    host: str
    port: int
    log_level: str


@dataclass(frozen=True, slots=True)
class StacRuntimeConfig:
    output_dir: str
    base_href: str
    collection_id: str
    out_dir: str


@dataclass(frozen=True, slots=True)
class PublishRuntimeConfig:
    api_base_url: str
    collection_id: str
    access_token: str
    item_json_path: str


def _choose(explicit: object | None, env_value: object | None, default: object) -> object:
    if explicit is not None:
        return explicit
    if env_value is not None:
        return env_value
    return default


def _choose_required(name: str, explicit: object | None, env_value: object | None) -> object:
    if explicit is not None:
        return explicit
    if env_value is not None:
        return env_value
    raise ConfigurationError(f"Missing required runtime setting '{name}'.")


def resolve_process_runtime(
    *,
    pipeline_config: str | None,
    output_dir: str | None,
    source_name: str | None,
) -> ProcessRuntimeConfig:
    environment = RuntimeEnvironment()
    return ProcessRuntimeConfig(
        pipeline_config=str(
            _choose(
                pipeline_config,
                environment.pipeline_config,
                "config/pipeline.demo.yaml",
            )
        ),
        output_dir_override=(
            str(_choose(output_dir, environment.output_dir, None))
            if output_dir is not None or environment.output_dir is not None
            else None
        ),
        source_name_override=(
            str(_choose(source_name, environment.source_name, None))
            if source_name is not None or environment.source_name is not None
            else None
        ),
    )


def resolve_service_runtime(
    *,
    output_dir: str | None,
    host: str | None,
    port: int | None,
    log_level: str | None,
) -> ServiceRuntimeConfig:
    environment = RuntimeEnvironment()
    resolved_port = port if port is not None else environment.port
    return ServiceRuntimeConfig(
        output_dir=str(_choose(output_dir, environment.output_dir, "demo_output")),
        host=str(_choose(host, environment.host, "127.0.0.1")),
        port=resolved_port if resolved_port is not None else 8000,
        log_level=str(_choose(log_level, environment.log_level, "info")).lower(),
    )


def resolve_stac_runtime(
    *,
    output_dir: str | None,
    base_href: str | None,
    collection_id: str | None,
    out_dir: str | None,
) -> StacRuntimeConfig:
    environment = RuntimeEnvironment()
    resolved_output_dir = str(_choose(output_dir, environment.output_dir, "demo_output"))
    resolved_out_dir = str(
        _choose(
            out_dir,
            None,
            str(Path(resolved_output_dir) / "stac"),
        )
    )
    return StacRuntimeConfig(
        output_dir=resolved_output_dir,
        base_href=str(
            _choose(
                base_href,
                environment.base_href,
                "https://example.org/heatwatch/demo_output",
            )
        ),
        collection_id=str(
            _choose(
                collection_id,
                environment.collection_id,
                "demo-marine-heat-stress-watch",
            )
        ),
        out_dir=resolved_out_dir,
    )


def resolve_publish_runtime(
    *,
    api_base_url: str | None,
    collection_id: str | None,
    access_token: str | None,
    item_json_path: str | None,
) -> PublishRuntimeConfig:
    environment = RuntimeEnvironment()
    return PublishRuntimeConfig(
        api_base_url=str(
            _choose_required(
                "HEATWATCH_API_BASE_URL",
                api_base_url,
                environment.api_base_url,
            )
        ),
        collection_id=str(
            _choose_required(
                "HEATWATCH_COLLECTION_ID",
                collection_id,
                environment.collection_id,
            )
        ),
        access_token=str(
            _choose_required(
                "HEATWATCH_ACCESS_TOKEN",
                access_token,
                environment.access_token,
            )
        ),
        item_json_path=str(
            _choose_required("item_json_path", item_json_path, None)
        ),
    )
