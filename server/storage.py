"""Pinned S3 versions. Only the project service handles the object credentials."""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .engine import Part, digest

FILES = {"design.sc", "design.step", "mesh.json", "report.json"}


class ObjectUnavailable(Exception):
    """The exact revision is unavailable or no longer verifiable."""


@dataclass(frozen=True)
class Settings:
    dsn: str
    bucket: str
    url: str
    key: str
    secret: str
    region: str = "us-east-1"

    @classmethod
    def from_env(cls):
        return cls(
            *(
                os.environ["CAD_" + k]
                for k in (
                    "PG_DSN",
                    "S3_BUCKET",
                    "S3_URL",
                    "S3_KEY",
                    "S3_SECRET",
                )
            ),
            region=os.getenv("CAD_S3_REGION", "us-east-1"),
        )


class ObjectStore:
    def __init__(self, settings: Settings):
        self.bucket = settings.bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.url,
            region_name=settings.region,
            aws_access_key_id=settings.key,
            aws_secret_access_key=settings.secret,
            config=Config(
                connect_timeout=5,
                read_timeout=15,
                retries={"max_attempts": 2},
                s3={"addressing_style": "path"},
                signature_version="s3v4",
            ),
        )

    def check_versioning(self):
        status = self.client.get_bucket_versioning(Bucket=self.bucket)
        if status.get("Status") != "Enabled":
            raise ObjectUnavailable("文件桶未启用版本控制，已停止写入")

    def save(self, project: str, part: Part) -> dict:
        if not part.report["ok"]:
            raise ValueError("未通过复核")
        part_id = uuid.uuid4().hex
        entries = {}
        for name, body in part.objects().items():
            key = f"cad-v01/{project}/{part_id}/{name}"
            reply = self.client.put_object(Bucket=self.bucket, Key=key, Body=body)
            version = reply.get("VersionId")
            if not version or version == "null":
                raise ObjectUnavailable("文件服务未返回版本号")
            entries[name] = {
                "version": version,
                "sha256": digest(body),
                "size": len(body),
            }
        manifest = {"id": part_id, "files": entries, "bucket": self.bucket}
        self.load(project, manifest)
        return manifest

    def get(self, project: str, manifest: dict, name: str) -> bytes:
        if manifest["bucket"] != self.bucket or name not in FILES:
            raise ObjectUnavailable("存储或文件类型与清单不符")
        entry = manifest["files"][name]
        key = f"cad-v01/{project}/{manifest['id']}/{name}"
        return self._pinned(key, entry)

    def save_review(self, project, identity, raw):
        self.check_versioning()
        key = f"cad-incoming/v1/{project}/{identity}/part.step"
        reply = self.client.put_object(Bucket=self.bucket, Key=key, Body=raw)
        version = reply.get("VersionId")
        if not version or version == "null":
            raise ObjectUnavailable("评估原件未取得有效的对象版本")
        entry = {"version": version, "sha256": digest(raw), "size": len(raw), "bucket": self.bucket}
        self._pinned(key, entry)
        return entry

    def read_review(self, project, identity, entry, limit):
        if (
            entry["bucket"] != self.bucket
            or entry["version"] in ("", "null", None)
            or not 0 < entry["size"] <= limit
        ):
            raise ObjectUnavailable("评估原件存储与记录不符")
        return self._pinned(f"cad-incoming/v1/{project}/{identity}/part.step", entry)

    def save_export(self, record, operation, raw):
        self.check_versioning()
        key = f"cad-retainer/v1/{record}/{operation}/fixed.zip"
        reply = self.client.put_object(
            Bucket=self.bucket, Key=key, Body=raw, ContentType="application/zip"
        )
        version = reply.get("VersionId")
        if not version or version == "null":
            raise ObjectUnavailable("出件未取得独立的存储版本")
        entry = {"version": version, "sha256": digest(raw), "size": len(raw), "bucket": self.bucket}
        self._pinned(key, entry)
        return entry

    def read_export(self, record, operation, entry, limit):
        if (
            entry["bucket"] != self.bucket
            or entry["version"] in ("", "null", None)
            or not 0 < entry["size"] <= limit
        ):
            raise ObjectUnavailable("出件存储与原版本不一致")
        return self._pinned(f"cad-retainer/v1/{record}/{operation}/fixed.zip", entry)

    def _pinned(self, key, entry):
        try:
            response = self.client.get_object(
                Bucket=self.bucket,
                Key=key,
                VersionId=entry["version"],
            )
            stream = response["Body"]
            try:
                data = stream.read(entry["size"] + 1)
            finally:
                stream.close()
        except (ClientError, BotoCoreError) as exc:
            raise ObjectUnavailable("指定文件版本暂时无法读取，请核对存储与备份") from exc
        if (
            response.get("VersionId") != entry["version"]
            or len(data) != entry["size"]
            or digest(data) != entry["sha256"]
        ):
            raise ObjectUnavailable("文件版本、长度或校验值不符，请恢复原始版本")
        return data

    def load(self, project: str, manifest: dict) -> dict:
        files = {f: self.get(project, manifest, f) for f in sorted(FILES)}
        report = json.loads(files["report.json"])
        if not (
            report["ok"]
            and all(report["checks"].values())
            and digest(files["design.sc"]) == report["nativeSha256"]
            and digest(files["design.step"]) == report["stepSha256"]
        ):
            raise ObjectUnavailable("复核结果与工程文件不匹配")
        return {"id": manifest["id"], "report": report, "mesh": json.loads(files["mesh.json"])}
