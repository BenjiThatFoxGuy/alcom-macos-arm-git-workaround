#!/usr/bin/env python3
"""Upload the macOS ALCOM DMG directly to Teldrive, without Actions artifacts."""

from __future__ import annotations

import datetime as dt
import json
import mimetypes
import os
import pathlib
import sys
import urllib.error
import urllib.request


CHUNK_SIZE = 8 * 1024 * 1024


def request(url: str, api_key: str, method: str, body: bytes | None = None, content_type: str = "application/json") -> tuple[bytes, dict[str, str]]:
    headers = {"X-Api-Key": api_key, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            return response.read(), dict(response.headers.items())
    except urllib.error.HTTPError as exc:
        detail = exc.read(1024).decode("utf-8", "replace").replace("\n", " ")
        raise RuntimeError(f"Teldrive returned HTTP {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Teldrive request failed: {exc.reason}") from None


def json_request(url: str, api_key: str, method: str, payload: dict | None = None) -> dict:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    data, _ = request(url, api_key, method, body)
    return json.loads(data) if data else {}


def api_root(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/api"):
        return base
    return base + "/api"


def upload_file(path: pathlib.Path, root: str, api_key: str, commit: str) -> dict:
    size = path.stat().st_size
    mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    name = f"ALCOM-{commit[:12]}{path.suffix}"
    session = json_request(
        root + "/v1/uploads",
        api_key,
        "POST",
        {
            "name": name,
            "size": size,
            "mimeType": mime_type,
            "modTime": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
            "preferredPartSize": CHUNK_SIZE,
            "conflictPolicy": "rename",
        },
    )
    upload_id = session.get("id")
    part_size = session.get("partSize")
    if not upload_id or not isinstance(part_size, int) or part_size < 1:
        raise RuntimeError("Teldrive returned an invalid upload session")

    try:
        with path.open("rb") as file:
            part_no = 1
            while chunk := file.read(part_size):
                request(
                    f"{root}/v1/uploads/{upload_id}/parts/{part_no}",
                    api_key,
                    "PUT",
                    chunk,
                    "application/octet-stream",
                )
                print(f"uploaded part {part_no} ({len(chunk)} bytes)", flush=True)
                part_no += 1
        result = json_request(root + f"/v1/uploads/{upload_id}/complete", api_key, "POST")
        return {"name": result.get("name", name), "id": result.get("id"), "size": size}
    except Exception:
        try:
            request(root + f"/v1/uploads/{upload_id}", api_key, "DELETE")
        except Exception:
            pass
        raise


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <bundle-directory>", file=sys.stderr)
        return 2
    base_url = os.environ.get("TELDRIVE_BASE_URL", "").strip()
    api_key = os.environ.get("TELDRIVE_API_KEY", "")
    if not base_url or not api_key:
        print("Set the TELDRIVE_BASE_URL repository variable and TELDRIVE_API_KEY secret.", file=sys.stderr)
        return 2
    bundle_dir = pathlib.Path(sys.argv[1])
    files = sorted(path for path in bundle_dir.rglob("*.dmg") if path.is_file())
    if not files:
        print(f"No DMG found under {bundle_dir}", file=sys.stderr)
        return 1
    root = api_root(base_url)
    commit = os.environ.get("GITHUB_SHA", "unknown")
    for path in files:
        print(f"Uploading {path.name} ({path.stat().st_size} bytes) to Teldrive", flush=True)
        result = upload_file(path, root, api_key, commit)
        print(f"Teldrive upload complete: {result['name']} (id={result['id']}, size={result['size']})", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"upload failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
