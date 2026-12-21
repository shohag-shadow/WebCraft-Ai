"""Helpers that turn the wireframe and content outputs into page specs."""

import re
from typing import Any


def unwrap_nested(value: Any, key: str) -> dict[str, Any]:
    """Return the inner dict when state stores output as {key: {...}}."""
    if not isinstance(value, dict):
        return {}
    inner = value.get(key)
    if isinstance(inner, dict):
        return inner
    return value


def page_slug(raw: Any, index: int) -> str:
    text = str(raw or "").strip().strip("/").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or ("home" if index == 0 else f"page-{index + 1}")


def page_filename(slug: str, index: int) -> str:
    if index == 0:
        return "index.html"
    return f"{slug}.html"


def build_page_specs(
    website_wireframe: Any,
    website_content: Any,
) -> list[dict[str, Any]]:
    """Build ordered page specs from the wireframe and match their content copy."""
    wireframe = unwrap_nested(website_wireframe, "website_wireframe")
    content = unwrap_nested(website_content, "website_content")

    wire_pages = wireframe.get("pages") if isinstance(wireframe.get("pages"), list) else []
    content_pages = content.get("pages") if isinstance(content.get("pages"), list) else []

    if not wire_pages and content_pages:
        wire_pages = [
            {
                "page_name": page.get("page_name") or page.get("slug") or f"Page {i + 1}",
                "slug": page.get("slug"),
                "sections": [],
            }
            for i, page in enumerate(content_pages)
        ]

    def _same_slug(left: str, right: str) -> bool:
        if left == right:
            return True
        home_names = {"home", "index"}
        return left in home_names and right in home_names

    specs: list[dict[str, Any]] = []
    used_copy_indices: set[int] = set()
    used_slugs: set[str] = set()
    for index, raw_page in enumerate(wire_pages[:3]):
        page = raw_page if isinstance(raw_page, dict) else {}
        slug = page_slug(page.get("slug"), index)
        if slug in used_slugs:
            suffix = 2
            while f"{slug}-{suffix}" in used_slugs:
                suffix += 1
            slug = f"{slug}-{suffix}"
        used_slugs.add(slug)
        page_name = str(page.get("page_name") or page.get("slug") or f"Page {index + 1}")
        copy_page: dict[str, Any] = {}
        matched_index: int | None = None
        for cand_index, candidate in enumerate(content_pages):
            if not isinstance(candidate, dict) or cand_index in used_copy_indices:
                continue
            cand_slug = page_slug(candidate.get("slug"), index)
            cand_name = str(candidate.get("page_name") or "").strip().lower()
            if _same_slug(cand_slug, slug) or (cand_name and cand_name == page_name.strip().lower()):
                copy_page = candidate
                matched_index = cand_index
                break
        if matched_index is None and index < len(content_pages):
            candidate = content_pages[index]
            if isinstance(candidate, dict) and index not in used_copy_indices:
                copy_page = candidate
                matched_index = index
        if matched_index is not None:
            used_copy_indices.add(matched_index)
        specs.append(
            {
                "order": index,
                "slug": slug,
                "page_name": page_name,
                "file_name": page_filename(slug, index),
                "blueprint": page,
                "copy": copy_page,
            }
        )

    if not specs and content_pages:
        for index, raw_page in enumerate(content_pages[:3]):
            page = raw_page if isinstance(raw_page, dict) else {}
            slug = page_slug(page.get("slug"), index)
            if slug in used_slugs:
                suffix = 2
                while f"{slug}-{suffix}" in used_slugs:
                    suffix += 1
                slug = f"{slug}-{suffix}"
            used_slugs.add(slug)
            page_name = str(page.get("slug") or f"Page {index + 1}")
            specs.append(
                {
                    "order": index,
                    "slug": slug,
                    "page_name": page_name,
                    "file_name": page_filename(slug, index),
                    "blueprint": {"page_name": page_name, "slug": slug, "sections": []},
                    "copy": page,
                }
            )

    for index, spec in enumerate(specs):
        spec["order"] = index
        spec["all_pages"] = [
            {
                "page_name": item["page_name"],
                "slug": item["slug"],
                "file_name": page_filename(item["slug"], idx),
            }
            for idx, item in enumerate(specs)
        ]

    return specs


def content_globals(website_content: Any) -> dict[str, Any]:
    content = unwrap_nested(website_content, "website_content")
    return {
        "global_navbar_cta": content.get("global_navbar_cta", ""),
        "global_footer_tagline": content.get("global_footer_tagline", ""),
    }
