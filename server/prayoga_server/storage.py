# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""File storage: a local folder (development, and the pilot server's disk) or S3-compatible object storage (AWS S3).

Browsers upload straight to storage: the API hands out a short-lived upload link
  * S3: a presigned form POST (the file never passes through the API server, and S3 refuses files larger
    than the size the user declared);
  * local: a signed URL of the API's own ``PUT /api/uploads/{token}`` endpoint.
Upload links: {"method": "PUT", "url", "headers"} or {"method": "POST", "url", "fields"} (multipart form,
fields first, then the file as "file").

Large files go in parts (resumable): PART_SIZE bytes each, numbered from 1, any order, each part sent again until it
is there (``parts`` lists what arrived); ``finish_parts`` joins them. Local: one file per part beside the object,
joined by appending (the disk holds the file plus one part at the peak). S3: a multipart upload (presigned
``upload_part`` URLs; the bucket's CORS must allow PUT and expose nothing else), found again by its key.
"""
from __future__ import annotations

import os
import shutil
import time
from typing import BinaryIO, Optional, Tuple

import jwt

from .config import Settings, get_settings

CHUNK = 1024 * 1024
PART_SIZE = 64 * 1024 * 1024          # bytes per part of a large upload (S3: at least 5 MB, at most 10 000 parts)


def part_count(size: int, part_size: int = None) -> int:
    ps = part_size or PART_SIZE
    return max(1, -(-int(size) // ps))


def part_bytes(size: int, n: int, part_size: int = None) -> int:
    """Bytes of part ``n`` (1-based) of a ``size``-byte file."""
    ps = part_size or PART_SIZE
    return int(min(ps, size - (n - 1) * ps))


class StorageError(RuntimeError):
    pass


class Storage:
    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...
    def put_file(self, key: str, path: str, content_type: str = "application/octet-stream") -> None: ...
    def open(self, key: str) -> BinaryIO: ...
    def download_to(self, key: str, path: str) -> None: ...
    def size(self, key: str) -> Optional[int]: ...          # None = the object does not exist
    def delete(self, key: str) -> None: ...
    def upload_link(self, key: str, max_bytes: int, content_type: str) -> dict: ...
    def download_link(self, key: str, filename: str) -> Optional[str]: ...   # None = serve through the API
    # parts (large uploads, resumable)
    def begin_parts(self, key: str, content_type: str) -> None: ...
    def part_link(self, key: str, n: int, max_bytes: int, content_type: str) -> dict: ...
    def parts(self, key: str) -> dict: ...                       # {part number: bytes} of the parts that arrived
    def finish_parts(self, key: str, count: int) -> None: ...
    def abort_parts(self, key: str) -> None: ...

    def get_bytes(self, key: str) -> bytes:
        with self.open(key) as fh:
            return fh.read()


def _inside(path: str, root: str) -> bool:
    """Whether ``path`` lies in ``root`` (or is it). Different drives (a key like "D:/x" on Windows) are not inside;
    os.path.commonpath raises ValueError for them, which also counts as not inside. Compared normalised (abspath,
    normcase). The same rule as tools/licensing/inventory.py's _inside (the server does not import the tools)."""
    p, r = (os.path.normcase(os.path.abspath(x)) for x in (path, root))
    if os.path.splitdrive(p)[0] != os.path.splitdrive(r)[0]:
        return False
    try:
        return os.path.commonpath([p, r]) == r
    except ValueError:
        return False


class LocalStorage(Storage):
    def __init__(self, root: str, settings: Settings):
        self.root = os.path.abspath(root)
        self.settings = settings
        os.makedirs(self.root, exist_ok=True)

    def path(self, key: str) -> str:
        p = os.path.abspath(os.path.join(self.root, key))
        if not _inside(p, self.root):
            raise StorageError("invalid storage key")
        return p

    def put_bytes(self, key, data, content_type="application/octet-stream"):
        p = self.path(key)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".part"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, p)

    def put_file(self, key, path, content_type="application/octet-stream"):
        p = self.path(key)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        shutil.copyfile(path, p + ".part")
        os.replace(p + ".part", p)

    def put_stream(self, key: str, stream, max_bytes: int) -> int:
        """Write a (sync) byte-chunk iterator; stops with StorageError past ``max_bytes``. Returns the size."""
        p = self.path(key)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        total = 0
        tmp = p + ".part"
        try:
            with open(tmp, "wb") as fh:
                for chunk in stream:
                    total += len(chunk)
                    if total > max_bytes:
                        raise StorageError("upload is larger than declared")
                    fh.write(chunk)
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return total

    def open(self, key):
        return open(self.path(key), "rb")

    def download_to(self, key, path):
        shutil.copyfile(self.path(key), path)

    def size(self, key):
        p = self.path(key)
        return os.path.getsize(p) if os.path.isfile(p) else None

    def delete(self, key):
        p = self.path(key)
        if os.path.isfile(p):
            os.remove(p)
        self.abort_parts(key)
        d = os.path.dirname(p)                        # tidy empty folders up to the root
        while d != self.root and os.path.isdir(d) and not os.listdir(d):
            os.rmdir(d)
            d = os.path.dirname(d)

    def upload_link(self, key, max_bytes, content_type):
        token = jwt.encode({"key": key, "max": int(max_bytes), "exp": int(time.time()) + self.settings.upload_url_ttl_s,
                            "typ": "upload"}, self.settings.secret_key, algorithm="HS256")
        return {"method": "PUT", "url": f"{self.settings.public_url.rstrip('/')}/api/uploads/{token}",
                "headers": {"Content-Type": content_type}}

    def read_upload_token(self, token: str) -> Tuple[str, int]:
        key, max_bytes, part = self.read_upload_token_part(token)
        if part:
            raise StorageError("invalid upload link")
        return key, max_bytes

    def read_upload_token_part(self, token: str) -> Tuple[str, int, int]:
        """(key, max bytes, part number or 0 for a whole file)."""
        try:
            data = jwt.decode(token, self.settings.secret_key, algorithms=["HS256"])
        except jwt.PyJWTError as exc:
            raise StorageError(f"invalid or expired upload link ({exc})") from None
        if data.get("typ") != "upload":
            raise StorageError("invalid upload link")
        return data["key"], int(data["max"]), int(data.get("part") or 0)

    # -- parts ------------------------------------------------------------------------------------------------------
    def part_path(self, key: str, n: int) -> str:
        return f"{self.path(key)}.part-{int(n):05d}"

    def begin_parts(self, key, content_type):
        os.makedirs(os.path.dirname(self.path(key)), exist_ok=True)

    def part_link(self, key, n, max_bytes, content_type):
        token = jwt.encode({"key": key, "max": int(max_bytes), "part": int(n),
                            "exp": int(time.time()) + self.settings.upload_url_ttl_s, "typ": "upload"},
                           self.settings.secret_key, algorithm="HS256")
        return {"method": "PUT", "url": f"{self.settings.public_url.rstrip('/')}/api/uploads/{token}",
                "headers": {"Content-Type": "application/octet-stream"}}

    def parts(self, key):
        base = os.path.basename(self.path(key)) + ".part-"
        d = os.path.dirname(self.path(key))
        out = {}
        if os.path.isdir(d):
            for fn in os.listdir(d):
                if fn.startswith(base) and fn[len(base):].isdigit():
                    out[int(fn[len(base):])] = os.path.getsize(os.path.join(d, fn))
        return out

    def finish_parts(self, key, count):
        """Join parts 1..count: the first becomes the file, the others are appended and removed one by one."""
        p = self.path(key)
        tmp = p + ".joining"
        os.replace(self.part_path(key, 1), tmp)
        with open(tmp, "ab") as out:
            for n in range(2, count + 1):
                part = self.part_path(key, n)
                with open(part, "rb") as src:
                    shutil.copyfileobj(src, out, CHUNK)
                os.remove(part)
        os.replace(tmp, p)

    def abort_parts(self, key):
        for n in self.parts(key):
            try:
                os.remove(self.part_path(key, n))
            except OSError:
                pass

    def download_link(self, key, filename):
        return None


class S3Storage(Storage):
    def __init__(self, settings: Settings):
        import boto3
        from botocore.config import Config
        self.settings = settings
        self.bucket = settings.s3_bucket
        common = dict(region_name=settings.s3_region, aws_access_key_id=settings.s3_access_key,
                      aws_secret_access_key=settings.s3_secret_key,
                      # AWS S3: bucket.s3.<region>.amazonaws.com; other S3-compatible stores: path-style
                      config=Config(signature_version="s3v4",
                                    s3={"addressing_style": "path" if settings.s3_endpoint_url else "virtual"}))
        self.client = boto3.client("s3", endpoint_url=settings.s3_endpoint_url, **common)
        public = settings.s3_public_endpoint_url or settings.s3_endpoint_url
        self.signer = boto3.client("s3", endpoint_url=public, **common) if public != settings.s3_endpoint_url \
            else self.client

    def ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except Exception:  # noqa: BLE001
            kw = {}
            if self.settings.s3_region and self.settings.s3_region != "us-east-1":
                kw["CreateBucketConfiguration"] = {"LocationConstraint": self.settings.s3_region}
            self.client.create_bucket(Bucket=self.bucket, **kw)

    def put_bytes(self, key, data, content_type="application/octet-stream"):
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def put_file(self, key, path, content_type="application/octet-stream"):
        self.client.upload_file(path, self.bucket, key, ExtraArgs={"ContentType": content_type})

    def open(self, key):
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"]

    def download_to(self, key, path):
        self.client.download_file(self.bucket, key, path)

    def size(self, key):
        try:
            return int(self.client.head_object(Bucket=self.bucket, Key=key)["ContentLength"])
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            if code in ("404", "NoSuchKey", "NotFound"):
                return None
            raise

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=key)
        self.abort_parts(key)

    # -- parts (S3 multipart upload, found again by its key) -----------------------------------------------------
    def _upload_ids(self, key) -> list:
        out = self.client.list_multipart_uploads(Bucket=self.bucket, Prefix=key).get("Uploads") or []
        return [u["UploadId"] for u in sorted(out, key=lambda u: u.get("Initiated") or 0) if u.get("Key") == key]

    def _upload_id(self, key) -> str:
        ids = self._upload_ids(key)
        if not ids:
            raise StorageError("no upload in parts was started for this file")
        return ids[-1]

    def begin_parts(self, key, content_type):
        if not self._upload_ids(key):
            self.client.create_multipart_upload(Bucket=self.bucket, Key=key, ContentType=content_type)

    def part_link(self, key, n, max_bytes, content_type):
        url = self.signer.generate_presigned_url(
            "upload_part", Params={"Bucket": self.bucket, "Key": key, "UploadId": self._upload_id(key),
                                   "PartNumber": int(n)}, ExpiresIn=self.settings.upload_url_ttl_s)
        return {"method": "PUT", "url": url, "headers": {}}

    def _list_parts(self, key) -> list:
        uid, out, marker = self._upload_id(key), [], 0
        while True:
            r = self.client.list_parts(Bucket=self.bucket, Key=key, UploadId=uid, PartNumberMarker=marker)
            out += r.get("Parts") or []
            if not r.get("IsTruncated"):
                return out
            marker = r.get("NextPartNumberMarker")

    def parts(self, key):
        try:
            return {int(p["PartNumber"]): int(p["Size"]) for p in self._list_parts(key)}
        except StorageError:
            return {}

    def finish_parts(self, key, count):
        parts = sorted(self._list_parts(key), key=lambda p: p["PartNumber"])[:count]
        self.client.complete_multipart_upload(
            Bucket=self.bucket, Key=key, UploadId=self._upload_id(key),
            MultipartUpload={"Parts": [{"ETag": p["ETag"], "PartNumber": p["PartNumber"]} for p in parts]})

    def abort_parts(self, key):
        try:
            for uid in self._upload_ids(key):
                self.client.abort_multipart_upload(Bucket=self.bucket, Key=key, UploadId=uid)
        except Exception:  # noqa: BLE001  (nothing to abort, or the store has no multipart listing)
            pass

    def upload_link(self, key, max_bytes, content_type):
        # a presigned POST (form upload): unlike a presigned PUT, S3 itself refuses files above max_bytes
        post = self.signer.generate_presigned_post(
            self.bucket, key, Fields={"Content-Type": content_type},
            Conditions=[["content-length-range", 0, int(max_bytes)], {"Content-Type": content_type}],
            ExpiresIn=self.settings.upload_url_ttl_s)
        return {"method": "POST", "url": post["url"], "fields": post["fields"]}

    def download_link(self, key, filename):
        safe = filename.replace('"', "")
        return self.signer.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key,
                                  "ResponseContentDisposition": f'attachment; filename="{safe}"'},
            ExpiresIn=self.settings.upload_url_ttl_s)


_storage: Optional[Storage] = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        s = get_settings()
        _storage = S3Storage(s) if s.storage_backend == "s3" else LocalStorage(s.storage_dir, s)
    return _storage


def set_storage(storage: Optional[Storage]) -> None:
    """Replace the storage backend (tests)."""
    global _storage
    _storage = storage


def object_key(owner_id: int, project_id: Optional[str], file_id: str, name: str) -> str:
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)[:120] or "file"
    return f"u{owner_id}/{project_id or 'nop'}/{file_id}/{safe}"
