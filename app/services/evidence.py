"""Private evidence-file validation, storage, and checksum helpers."""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import shutil
import tempfile
import unicodedata
import uuid
from typing import BinaryIO


CHUNK_SIZE = 64 * 1024
MAX_DISPLAY_FILENAME_LENGTH = 255
_STORAGE_KEY_PATTERN = re.compile(r"[0-9a-f]{32}\.(?:jpg|jpeg|png|mp4|pdf)\Z")

_FORMAT_SIGNATURES = {
    ".jpg": ("image/jpeg", 4, lambda data: data.startswith(b"\xff\xd8\xff")),
    ".jpeg": ("image/jpeg", 4, lambda data: data.startswith(b"\xff\xd8\xff")),
    ".png": ("image/png", 8, lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
    ".mp4": ("video/mp4", 12, lambda data: data[4:8] == b"ftyp"),
    ".pdf": ("application/pdf", 8, lambda data: data.startswith(b"%PDF-")),
}


class EvidenceUploadError(ValueError):
    """The submitted name, format, or contents are not an accepted evidence file."""


class EvidenceTooLargeError(EvidenceUploadError):
    """The uploaded content exceeded the configured maximum size."""


class EvidenceStorageError(RuntimeError):
    """The configured private storage location is invalid or unavailable."""


@dataclass(frozen=True)
class StoredEvidenceFile:
    storage_key: str
    filename: str
    file_type: str
    file_size: int
    sha256_hash: str


def normalize_display_filename(original_name: str | None) -> str:
    if not original_name:
        raise EvidenceUploadError("A filename is required.")
    normalized = unicodedata.normalize("NFKC", original_name).replace("\\", "/")
    filename = normalized.rsplit("/", 1)[-1]
    filename = "".join(
        character
        for character in filename
        if not unicodedata.category(character).startswith("C")
    ).strip(" .")
    if not filename or filename in {".", ".."}:
        raise EvidenceUploadError("The filename is invalid.")
    if len(filename) > MAX_DISPLAY_FILENAME_LENGTH:
        suffix = Path(filename).suffix
        stem_length = MAX_DISPLAY_FILENAME_LENGTH - len(suffix)
        filename = f"{filename[:stem_length]}{suffix}"
    return filename


def resolve_storage_root(storage_directory: Path, public_directory: Path) -> Path:
    try:
        root = storage_directory.expanduser().resolve()
        public = public_directory.resolve()
        if root == public or public in root.parents:
            raise EvidenceStorageError(
                "Evidence storage must be outside the public static directory."
            )
        root.mkdir(parents=True, exist_ok=True)
        if not root.is_dir():
            raise EvidenceStorageError("Evidence storage is not a directory.")
    except EvidenceStorageError:
        raise
    except OSError as exc:
        raise EvidenceStorageError("Evidence storage is unavailable.") from exc
    return root


def _detect_file_type(signature: bytes, filename: str) -> tuple[str, str]:
    extension = Path(filename).suffix.lower()
    if extension not in {".jpg", ".jpeg", ".png", ".mp4", ".pdf"}:
        raise EvidenceUploadError("This evidence file format is not supported.")
    file_type, minimum_size, signature_check = _FORMAT_SIGNATURES[extension]
    if len(signature) >= minimum_size and signature_check(signature):
        return extension, file_type
    raise EvidenceUploadError("The file contents do not match a supported file signature.")


def store_evidence_upload(
    source: BinaryIO,
    original_name: str | None,
    storage_root: Path,
    max_size_bytes: int,
) -> StoredEvidenceFile:
    filename = normalize_display_filename(original_name)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".shield-upload-", suffix=".tmp", dir=storage_root
    )
    signature = bytearray()
    digest = hashlib.sha256()
    file_size = 0
    storage_key = None
    destination_descriptor = None
    destination_path = None
    destination_created = False
    try:
        with os.fdopen(descriptor, "wb") as temporary_file:
            while True:
                chunk = source.read(CHUNK_SIZE)
                if not chunk:
                    break
                file_size += len(chunk)
                if file_size > max_size_bytes:
                    raise EvidenceTooLargeError("The evidence file exceeds the configured size limit.")
                if len(signature) < 16:
                    signature.extend(chunk[: 16 - len(signature)])
                digest.update(chunk)
                temporary_file.write(chunk)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        if file_size == 0:
            raise EvidenceUploadError("Empty files cannot be uploaded.")
        extension, file_type = _detect_file_type(bytes(signature), filename)

        for _attempt in range(3):
            storage_key = f"{uuid.uuid4().hex}{extension}"
            destination_path = storage_root / storage_key
            try:
                destination_descriptor = os.open(
                    destination_path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                    0o600,
                )
                destination_created = True
                break
            except FileExistsError:
                destination_descriptor = None
        if destination_descriptor is None or storage_key is None:
            raise EvidenceStorageError("Could not allocate a unique evidence filename.")

        with os.fdopen(destination_descriptor, "wb") as destination:
            destination_descriptor = None
            with open(temporary_name, "rb") as temporary_file:
                shutil.copyfileobj(temporary_file, destination, CHUNK_SIZE)
            destination.flush()
            os.fsync(destination.fileno())

        return StoredEvidenceFile(
            storage_key=storage_key,
            filename=filename,
            file_type=file_type,
            file_size=file_size,
            sha256_hash=digest.hexdigest(),
        )
    except Exception:
        if destination_descriptor is not None:
            os.close(destination_descriptor)
        if destination_created and destination_path is not None and destination_path.exists():
            destination_path.unlink()
        raise
    finally:
        temporary_path = Path(temporary_name)
        if temporary_path.exists():
            temporary_path.unlink()


def resolve_storage_path(storage_root: Path, storage_key: str) -> Path | None:
    if not _STORAGE_KEY_PATTERN.fullmatch(storage_key):
        return None
    candidate = storage_root / storage_key
    try:
        if candidate.is_symlink():
            return None
        resolved = candidate.resolve(strict=False)
    except OSError:
        return None
    if resolved.parent != storage_root:
        return None
    return resolved


def calculate_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as evidence_file:
        while chunk := evidence_file.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def remove_stored_evidence(storage_root: Path, storage_key: str) -> None:
    path = resolve_storage_path(storage_root, storage_key)
    if path is not None:
        path.unlink(missing_ok=True)
