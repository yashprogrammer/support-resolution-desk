"""Read the Markdown files. One folder per shop, one file per article, the first "# " line is its title."""
import asyncio
import pathlib
from dataclasses import dataclass

from desk import config


@dataclass(frozen=True)
class Article:
    shop: str
    id: str
    title: str
    body: str


def parse(path: str, text: str) -> Article:
    """`path` is "<shop>/<article id>.md"."""
    shop, name = path.split("/")[-2:]
    heading, _, body = text.strip().partition("\n")
    if not heading.startswith("# ") or not body.strip():
        raise ValueError(f'{path} needs a "# Title" line followed by text')
    return Article(shop, name.removesuffix(".md"), heading[2:].strip(), body.strip())


def _from_bucket(bucket: str) -> list[Article]:
    import boto3
    s3 = boto3.client("s3", region_name=config.AWS_REGION)
    keys = [o["Key"] for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket) for o in page.get("Contents", [])]
    return [parse(key, s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode()) for key in keys if key.endswith(".md")]


def _from_folder(folder: pathlib.Path) -> list[Article]:
    return [parse(path.as_posix(), path.read_text()) for path in folder.glob("*/*.md")]


def _load() -> list[Article]:
    bucket = config.KNOWLEDGE_BUCKET
    found = _from_bucket(bucket) if bucket else _from_folder(pathlib.Path(config.KNOWLEDGE_DIR))
    if not found:
        raise RuntimeError(f"no help articles in {bucket or config.KNOWLEDGE_DIR}")
    return sorted(found, key=lambda a: (a.shop, a.id))


async def load() -> list[Article]:
    return await asyncio.to_thread(_load)
