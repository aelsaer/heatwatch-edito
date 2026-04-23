from __future__ import annotations

from pathlib import Path

import requests


def post_item_to_edito(
    *,
    api_base_url: str,
    collection_id: str,
    access_token: str,
    item_json_path: str | Path,
) -> requests.Response:
    path = Path(item_json_path)
    payload = path.read_text(encoding="utf-8")
    response = requests.post(
        f"{api_base_url.rstrip('/')}/collections/{collection_id}/items",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        data=payload,
        timeout=60,
    )
    response.raise_for_status()
    return response
