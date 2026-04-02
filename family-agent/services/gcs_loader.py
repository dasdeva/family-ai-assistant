"""Load and concatenate text context files from a GCS bucket."""

from __future__ import annotations

import logging
from typing import List

from google.cloud import storage
from google.cloud.exceptions import GoogleCloudError

logger = logging.getLogger(__name__)

# Only load plain text blobs (by name) to avoid stuffing binary objects
_TEXT_SUFFIXES = (".txt", ".md", ".csv")


def _is_text_blob_name(name: str) -> bool:
    base = name.rsplit("/", maxsplit=1)[-1]
    if not base or base.startswith("."):
        return False
    lower = base.lower()
    return any(lower.endswith(s) for s in _TEXT_SUFFIXES)


def load_family_context(bucket_name: str, prefix: str = "") -> str:
    """
    Download all text-like objects from ``bucket_name`` (optional ``prefix``)
    and concatenate their contents into one string for the model context.

    Blobs are processed in lexicographic order by name for stable output.
    """
    if not bucket_name:
        raise ValueError("bucket_name must be non-empty")

    client = storage.Client()
    bucket = client.bucket(bucket_name)

    try:
        blobs: List[storage.Blob] = list(client.list_blobs(bucket, prefix=prefix or None))
    except GoogleCloudError as e:
        logger.exception("Failed to list GCS bucket %s: %s", bucket_name, e)
        raise

    text_blobs = sorted(
        (b for b in blobs if b.name and not b.name.endswith("/") and _is_text_blob_name(b.name)),
        key=lambda b: b.name,
    )

    chunks: List[str] = []
    for blob in text_blobs:
        try:
            data = blob.download_as_bytes()
        except GoogleCloudError as e:
            logger.warning("Skipping blob %s (download failed): %s", blob.name, e)
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            logger.warning("Skipping blob %s (not valid UTF-8)", blob.name)
            continue
        chunks.append(f"### File: {blob.name}\n{text.strip()}\n")

    if not chunks:
        logger.warning("No text context files found in gs://%s", bucket_name)

    return "\n".join(chunks)
