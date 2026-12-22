import re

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


@tool("get_element_by_id")
def get_element_by_id(pages: list[str], page_no: int, id: str) -> dict[str, object]:
    """Return the HTML element with this id on a 1-based page number."""
    if not id.strip():
        raise ValueError("id must not be empty.")
    soup = BeautifulSoup(_get_page(pages, page_no), "html.parser")
    element = soup.find(id=id)
    if element is None:
        raise ValueError(f"No element with id '{id}' found on page {page_no}.")
    return {
        "page_no": page_no,
        "id": id,
        "element": str(element),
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
            matches.append(
                {
                    "page_no": page_no,
                    "tag": tag.name,
                    "id": tag.get("id"),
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
    """Replace the element with this id and return the updated pages."""
    if not id.strip():
        raise ValueError("id must not be empty.")
    if not new_element.strip():
        raise ValueError("new_element must not be empty.")

    updated_pages = list(pages)
    soup = BeautifulSoup(_get_page(updated_pages, page_no), "html.parser")
    element = soup.find(id=id)
    if element is None:
        raise ValueError(f"No element with id '{id}' found on page {page_no}.")

    fragment = BeautifulSoup(new_element, "html.parser")
    replacement_nodes = list(fragment.contents)
    if not replacement_nodes:
        raise ValueError("new_element must contain valid HTML or text.")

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
