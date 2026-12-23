import re
from typing import Any

from bs4 import BeautifulSoup, Tag
from langchain.tools import tool


def _get_page(pages: list[str], page_no: int) -> str:
    if not pages:
        raise ValueError("pages must contain at least one HTML document.")
    if page_no < 1 or page_no > len(pages):
        raise ValueError(f"page_no must be between 1 and {len(pages)}.")
    if not isinstance(pages[page_no - 1], str):
        raise TypeError(f"Page {page_no} must be an HTML string.")
    return pages[page_no - 1]


def _normalized_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def _find_element(soup: BeautifulSoup, element_id: str) -> Tag | None:
    element = soup.find(id=element_id)
    if isinstance(element, Tag):
        return element
    element = soup.find(attrs={"data-wireframe-section-id": element_id})
    return element if isinstance(element, Tag) else None


def _html_id(section_id: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9_-]+", "-", section_id.strip()).strip("-_")
    if not normalized:
        normalized = "section"
    if not normalized[0].isalpha():
        normalized = f"section-{normalized}"
    return normalized


def ensure_wireframe_section_ids(
    html: str,
    page_wireframe: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Assign stable HTML IDs to page sections in wireframe order and report mismatches."""
    raw_sections = page_wireframe.get("sections", [])
    if not isinstance(raw_sections, list):
        raw_sections = []
        errors = ["Wireframe sections must be a list."]
    else:
        errors = []

    sections: list[dict[str, Any]] = []
    for index, section in enumerate(raw_sections):
        if not isinstance(section, dict):
            errors.append(f"Wireframe section {index + 1} is not an object.")
            continue
        section_id = section.get("section_id")
        if not isinstance(section_id, str) or not section_id.strip():
            errors.append(f"Wireframe section {index + 1} has no valid section_id.")
            continue
        sections.append(section)

    try:
        sections.sort(key=lambda section: int(section.get("order", 0) or 0))
    except (TypeError, ValueError):
        errors.append("Wireframe section order values must be integers.")
    section_ids = [str(section["section_id"]).strip() for section in sections]
    duplicate_ids = sorted(
        {section_id for section_id in section_ids if section_ids.count(section_id) > 1}
    )
    if duplicate_ids:
        errors.append(
            "Wireframe section IDs must be unique; duplicates: "
            + ", ".join(duplicate_ids)
            + "."
        )

    soup = BeautifulSoup(html, "html.parser")
    main = soup.find("main")
    section_tags: list[Tag] = []
    if isinstance(main, Tag):
        section_tags = [
            tag
            for tag in main.find_all("section")
            if tag.find_parent("section") is None
        ]
    elif sections:
        errors.append("Generated page has no <main> element for its wireframe sections.")

    if len(section_tags) != len(sections):
        errors.append(
            f"Wireframe defines {len(sections)} section(s), but page contains "
            f"{len(section_tags)} top-level <section> element(s) inside <main>."
        )

    expected_count = min(len(section_tags), len(sections))
    original_id_counts: dict[str, int] = {}
    for tag in soup.find_all(id=True):
        old_id = str(tag.get("id", ""))
        original_id_counts[old_id] = original_id_counts.get(old_id, 0) + 1

    mapped_sections = list(zip(sections[:expected_count], section_tags[:expected_count]))
    mapped_tags = {id(tag) for _, tag in mapped_sections}
    used_ids = {
        str(tag.get("id"))
        for tag in soup.find_all(id=True)
        if id(tag) not in mapped_tags
    }
    assigned: list[dict[str, str]] = []
    old_to_new: dict[str, str] = {}
    changed = False

    for wireframe_section, tag in mapped_sections:
        source_id = str(wireframe_section["section_id"]).strip()
        base_id = _html_id(source_id)
        html_id = base_id
        suffix = 2
        while html_id in used_ids:
            html_id = f"{base_id}-{suffix}"
            suffix += 1

        old_id = str(tag.get("id", "")).strip()
        if old_id != html_id:
            if old_id and original_id_counts.get(old_id) == 1:
                old_to_new[old_id] = html_id
            tag["id"] = html_id
            changed = True
        if tag.get("data-wireframe-section-id") != source_id:
            tag["data-wireframe-section-id"] = source_id
            changed = True
        used_ids.add(html_id)
        assigned.append(
            {
                "section_id": source_id,
                "html_id": html_id,
            }
        )

    if old_to_new:
        for tag in soup.find_all(href=True):
            href = str(tag.get("href", ""))
            if href.startswith("#") and href[1:] in old_to_new:
                tag["href"] = f"#{old_to_new[href[1:]]}"
                changed = True

    report = {
        "passed": not errors and len(assigned) == len(sections),
        "expected_sections": len(sections),
        "found_sections": len(section_tags),
        "assigned_ids": assigned,
        "errors": errors,
    }
    return (str(soup) if changed else html), report


@tool("get_element_by_id")
def get_element_by_id(pages: list[str], page_no: int, id: str) -> dict[str, object]:
    """Return an element by HTML id or wireframe section_id on a 1-based page number."""
    if not id.strip():
        raise ValueError("id must not be empty.")
    soup = BeautifulSoup(_get_page(pages, page_no), "html.parser")
    element = _find_element(soup, id)
    if element is None:
        raise ValueError(f"No element with id '{id}' found on page {page_no}.")
    return {
        "page_no": page_no,
        "id": id,
        "element": str(element),
    }


@tool("get_parent_element_by_id")
def get_parent_element_by_id(
    pages: list[str],
    page_no: int,
    id: str,
) -> dict[str, object]:
    """Return the direct parent element of an element found by HTML id or wireframe section_id."""
    if not id.strip():
        raise ValueError("id must not be empty.")
    soup = BeautifulSoup(_get_page(pages, page_no), "html.parser")
    element = _find_element(soup, id)
    if element is None:
        raise ValueError(f"No element with id '{id}' found on page {page_no}.")
    parent = element.find_parent()
    if not isinstance(parent, Tag):
        raise ValueError(f"Element with id '{id}' has no parent element on page {page_no}.")
    return {
        "page_no": page_no,
        "id": id,
        "parent_tag": parent.name,
        "parent_id": parent.get("id"),
        "parent_element": str(parent),
    }


@tool("get_element_by_text")
def get_element_by_text(pages: list[str], text: str) -> dict[str, object]:
    """Find the deepest elements containing this case-insensitive text on all pages."""
    query = _normalized_text(text)
    if not query:
        raise ValueError("text must not be empty.")

    matches: list[dict[str, object]] = []
    for page_no, html in enumerate(pages, start=1):
        if not isinstance(html, str):
            raise TypeError(f"Page {page_no} must be an HTML string.")
        soup = BeautifulSoup(html, "html.parser")
        matching_tags = [
            tag
            for tag in soup.find_all(True)
            if query in _normalized_text(tag.get_text(" ", strip=True))
        ]
        matching_ids = {id(tag) for tag in matching_tags}
        for tag in matching_tags:
            if any(id(descendant) in matching_ids for descendant in tag.find_all(True)):
                continue
            section = tag if tag.name == "section" else tag.find_parent("section")
            matches.append(
                {
                    "page_no": page_no,
                    "tag": tag.name,
                    "id": tag.get("id"),
                    "section_id": (
                        section.get("data-wireframe-section-id") or section.get("id")
                        if isinstance(section, Tag)
                        else None
                    ),
                    "element": str(tag),
                }
            )

    if not matches:
        raise ValueError(f"No elements containing '{text}' were found.")
    return {"text": text, "matches": matches}


@tool("update_element")
def update_element(
    pages: list[str],
    page_no: int,
    id: str,
    new_element: str,
) -> dict[str, object]:
    """Replace an element by HTML id or wireframe section_id and return the updated pages."""
    if not id.strip():
        raise ValueError("id must not be empty.")
    if not new_element.strip():
        raise ValueError("new_element must not be empty.")

    updated_pages = list(pages)
    soup = BeautifulSoup(_get_page(updated_pages, page_no), "html.parser")
    element = _find_element(soup, id)
    if element is None:
        raise ValueError(f"No element with id '{id}' found on page {page_no}.")

    fragment = BeautifulSoup(new_element, "html.parser")
    replacement_nodes = list(fragment.contents)
    if not replacement_nodes:
        raise ValueError("new_element must contain valid HTML or text.")

    wireframe_section_id = element.get("data-wireframe-section-id")
    if wireframe_section_id is not None:
        replacement_tags = [node for node in replacement_nodes if isinstance(node, Tag)]
        non_whitespace_nodes = [
            node
            for node in replacement_nodes
            if not isinstance(node, str) or node.strip()
        ]
        if len(replacement_tags) != 1 or non_whitespace_nodes != replacement_tags:
            raise ValueError(
                "Replacing a wireframe section requires exactly one root HTML element."
            )
        replacement_tags[0]["id"] = element.get("id")
        replacement_tags[0]["data-wireframe-section-id"] = wireframe_section_id

    for node in replacement_nodes:
        element.insert_before(node)
    element.extract()
    updated_pages[page_no - 1] = str(soup)

    return {
        "pages": updated_pages,
        "page_no": page_no,
        "id": id,
        "updated_element": "".join(str(node) for node in replacement_nodes),
    }
