"""Versioned page extraction, local source tools and reusable policy scopes."""

import base64
import hashlib
import json
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pymupdf

from planning.store import Store, digest


def registered_sources(root: Path) -> list[dict[str, Any]]:
    """Allow only explicitly versioned local legal originals; never fetch at runtime."""
    registry = root / "config/supplemental_sources.json"
    if not registry.exists():
        return []
    result = []
    allowed = (root / "artifacts/external_source_reviews").resolve()
    for entry in json.loads(registry.read_text())["sources"]:
        path = (root / entry["path"]).resolve()
        if (
            not path.is_relative_to(allowed)
            or path.suffix not in (".xml", ".pdf")
            or entry["role"] not in ("legal_framework", "guidance")
        ):
            raise ValueError(
                "Supplemental source is outside the reviewed legal-source scope"
            )
        raw = path.read_bytes()
        if len(raw) > 1000000 or hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError(
                "Supplemental source version/hash changed; source review required"
            )
        result.append({**entry, "resolved_path": str(path)})
    return result


def _source_pdfs(
    data: Path, case_id: str | None, policies_only: bool = False,
) -> Iterator[tuple[str, Path]]:
    folders = [
        ("policy", data / "local_policy"),
        ("policy", data / "national_policy"),
        ("case", data / "doncaster" / "applications"),
    ]
    for kind, folder in folders:
        if kind == "case" and policies_only:
            continue
        for path in sorted(folder.rglob("*.pdf")):
            if kind == "case" and case_id is not None and path.parent.name != case_id:
                continue
            if not path.resolve().is_relative_to(data.resolve()):
                raise ValueError("Source path escapes the supplied data directory")
            yield kind, path


def ingest(data: Path, store: Store, *, case_id: str | None = None, policies_only: bool = False) -> Any:
    """Extract only the allowlisted source corpora and preserve every physical page."""
    count = pages = low_text = 0
    active_source_ids: set[str] = set()
    for kind, path in _source_pdfs(data, case_id, policies_only):
        original = path.read_bytes()
        sha = hashlib.sha256(original).hexdigest()
        document_id = digest(path.relative_to(data).as_posix() + sha)[:20]
        active_source_ids.add(document_id)
        document_case = path.parent.name if kind == "case" else None
        with pymupdf.open(stream=original) as pdf:
            store.put_document(
                document_id, kind, document_case, str(path.resolve()), sha, len(pdf)
            )
            existing = store.document_pages(document_id)
            if len(existing) == len(pdf):
                texts = [row["text"] for row in existing]
            else:
                texts = [page.get_text(sort=True) for page in pdf]
                for number, text in enumerate(texts, 1):
                    store.put_page(document_id, number, text)
            count += 1
            pages += len(pdf)
            low_text += sum(len(text.strip()) < 80 for text in texts)
    supplemental = registered_sources(data.parent)
    for entry in supplemental:
        path = Path(entry["resolved_path"])
        if path.suffix == ".pdf":
            with pymupdf.open(path) as pdf:
                texts = [page.get_text(sort=True) for page in pdf]
        else:
            body = ET.fromstring(path.read_bytes()).find(
                ".//{http://www.legislation.gov.uk/namespaces/legislation}Body"
            )
            if body is None:
                raise ValueError("Registered legislation has no original body")
            texts = [" ".join(" ".join(body.itertext()).split())]
        if not any(texts):
            raise ValueError("Registered reference has no original text")
        document_id = digest("registered:" + entry["path"] + entry["sha256"])[:20]
        active_source_ids.add(document_id)
        store.put_document(
            document_id, "policy", None, str(path), entry["sha256"], len(texts)
        )
        for number, text in enumerate(texts, 1):
            store.put_page(document_id, number, text)
        count += 1
    # Reconcile removals as well as replacements. Keep historical rows for audit,
    # while active retrieval and bank admission use only the current allowlist.
    removed = [
        (d["id"],)
        for d in store.documents()
        if (d["kind"] == "policy" or (d["kind"] == "case" and not policies_only and (case_id is None or d["case_id"] == case_id))) and d["id"] not in active_source_ids
    ]
    store.db.executemany("UPDATE documents SET active=0 WHERE id=?", removed)
    store.db.commit()
    return {
        "documents": count,
        "pages": pages,
        "low_text_pages": low_text,
        "supplemental_documents": len(supplemental),
    }


def case_pages(store: Any, case_id: Any) -> Any:
    """Collect all documents belonging to one active case."""
    return [
        {**page, "path": document["path"]}
        for document in store.documents(kind="case", case_id=case_id)
        for page in store.document_pages(document["id"])
    ]


def verify_source_files(
    data: Path, store: Store, case_id: str,
    case_manifest: dict[str, str], policy_manifest: dict[str, str],
) -> None:
    """Compare the admitted case and policy documents with the originals before export."""
    current: dict[str, dict[Path, str]] = {"case": {}, "policy": {}}
    try:
        for kind, path in _source_pdfs(data, case_id):
            current[kind][path.resolve()] = hashlib.sha256(path.read_bytes()).hexdigest()
        for source in registered_sources(data.parent):
            current["policy"][Path(source["resolved_path"])] = source["sha256"]
    except OSError as exc:
        raise ValueError("An original source could not be read before export") from exc
    for kind, manifest in (("case", case_manifest), ("policy", policy_manifest)):
        expected = {
            Path(doc["path"]): manifest[doc["id"]]
            for doc in store.documents(kind=kind, case_id=case_id if kind == "case" else None)
            if doc["id"] in manifest
        }
        if len(expected) != len(manifest) or expected != current[kind]:
            raise ValueError(f"{kind.title()} sources changed during investigation")


def render_page(
    store: Store, source_id: str, case_id: str, *, pixels: Any = 1600
) -> Any:
    """Render the cited source version and reject a changed original PDF."""
    page = store.read_pages([source_id], case_id=case_id)[0]
    if page["kind"] == "fixture" or Path(page["path"]).suffix.casefold() != ".pdf":
        raise ValueError(
            "This is a structured fixture record; read its text instead of rendering a PDF"
        )
    target = (
        store.path.parent / "images" / f"{source_id.replace(':', '-')}-{pixels}.jpg"
    )
    target.parent.mkdir(exist_ok=True)
    if not target.exists():
        original = Path(page["path"]).read_bytes()
        if hashlib.sha256(original).hexdigest() != page["sha"]:
            raise ValueError(
                "Original PDF changed; re-ingest before inspecting this version"
            )
        with pymupdf.open(stream=original) as pdf:
            source = pdf[page["page"] - 1]
            scale = pixels / max(source.rect.width, source.rect.height)
            source.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).save(
                target
            )
    return target


def image_blocks(
    store: Any, source_ids: Any, case_id: Any, *, pixels: Any = 1600
) -> Any:
    """Attach original page images with reconstructable source identifiers."""
    blocks = []
    for source_id in source_ids:
        path = render_page(store, source_id, case_id, pixels=pixels)
        blocks.extend(
            [
                {
                    "type": "text",
                    "text": f"Original PDF page [{source_id}]. Cite this source ID for visual observations.",
                },
                {
                    "type": "image_url",
                    "image_url": {
                        "url": "data:image/jpeg;base64,"
                        + base64.b64encode(path.read_bytes()).decode(),
                        "detail": "high",
                    },
                },
            ]
        )
    return blocks


def tool_schema(name: Any, description: Any, properties: Any, required: Any) -> Any:
    """Declare a narrowly scoped, schema-validated source tool."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
            "strict": True,
        },
    }
