from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from heatwatch.api import create_app
from heatwatch.metadata import generate_output_stac_items, post_item_to_edito
from heatwatch.pipeline import run_pipeline
from heatwatch.runtime import (
    resolve_process_runtime,
    resolve_publish_runtime,
    resolve_service_runtime,
    resolve_stac_runtime,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="heatwatch")
    subparsers = parser.add_subparsers(dest="command", required=True)

    process_parser = subparsers.add_parser("process")
    process_sub = process_parser.add_subparsers(dest="process_command", required=True)
    run_parser = process_sub.add_parser("run")
    run_parser.add_argument("--pipeline-config")
    run_parser.add_argument("--output-dir")
    run_parser.add_argument("--source-name")

    serve_parser = subparsers.add_parser("serve")
    serve_parser.add_argument("--output-dir")
    serve_parser.add_argument("--host")
    serve_parser.add_argument("--port", type=int)
    serve_parser.add_argument("--log-level")

    package_parser = subparsers.add_parser("package-stac")
    package_parser.add_argument("--output-dir")
    package_parser.add_argument("--base-href")
    package_parser.add_argument("--collection-id")
    package_parser.add_argument("--out-dir")

    publish_parser = subparsers.add_parser("publish-edito-item")
    publish_parser.add_argument("--api-base-url")
    publish_parser.add_argument("--collection-id")
    publish_parser.add_argument("--access-token")
    publish_parser.add_argument("--item-json-path", required=True)
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    if args.command == "process" and args.process_command == "run":
        process_runtime = resolve_process_runtime(
            pipeline_config=args.pipeline_config,
            output_dir=args.output_dir,
            source_name=args.source_name,
        )
        output_dir = run_pipeline(
            process_runtime.pipeline_config,
            output_dir_override=process_runtime.output_dir_override,
            source_name_override=process_runtime.source_name_override,
        )
        print(f"HeatWatch pipeline completed. Outputs written to {output_dir}")
        return

    if args.command == "serve":
        service_runtime = resolve_service_runtime(
            output_dir=args.output_dir,
            host=args.host,
            port=args.port,
            log_level=args.log_level,
        )
        app = create_app(service_runtime.output_dir)
        uvicorn.run(
            app,
            host=service_runtime.host,
            port=service_runtime.port,
            log_level=service_runtime.log_level,
        )
        return

    if args.command == "package-stac":
        stac_runtime = resolve_stac_runtime(
            output_dir=args.output_dir,
            base_href=args.base_href,
            collection_id=args.collection_id,
            out_dir=args.out_dir,
        )
        item_paths = generate_output_stac_items(
            Path(stac_runtime.output_dir),
            base_href=stac_runtime.base_href,
            collection_id=stac_runtime.collection_id,
            out_dir=Path(stac_runtime.out_dir),
        )
        for item_path in item_paths:
            print(item_path)
        return

    if args.command == "publish-edito-item":
        publish_runtime = resolve_publish_runtime(
            api_base_url=args.api_base_url,
            collection_id=args.collection_id,
            access_token=args.access_token,
            item_json_path=args.item_json_path,
        )
        response = post_item_to_edito(
            api_base_url=publish_runtime.api_base_url,
            collection_id=publish_runtime.collection_id,
            access_token=publish_runtime.access_token,
            item_json_path=publish_runtime.item_json_path,
        )
        print(response.status_code)
        print(response.text)
        return

    parser.error("Unhandled command")


if __name__ == "__main__":
    main()
