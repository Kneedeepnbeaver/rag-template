"""
Citation formatting utilities (best-effort).

Goal: provide structured, deterministic citation strings that prompts can reference.
We keep formatting intentionally simple and robust to missing fields.
"""

from __future__ import annotations

from typing import Dict, Any, Optional


def _clean(s: Optional[str]) -> str:
    if not s:
        return ""
    return " ".join(str(s).strip().split())


def _first_author(author: str) -> str:
    a = _clean(author)
    if not a:
        return ""
    # Split on common separators; take first chunk.
    for sep in [";", " and ", ",", "&"]:
        if sep in a:
            return _clean(a.split(sep)[0])
    return a


def _year(doc: Dict[str, Any]) -> str:
    y = _clean(doc.get("citation_year"))
    return y


def _title(doc: Dict[str, Any]) -> str:
    return _clean(doc.get("citation_title")) or _clean(doc.get("Document Title")) or _clean(doc.get("Filename"))


def _publisher(doc: Dict[str, Any]) -> str:
    return _clean(doc.get("citation_publisher")) or _clean(doc.get("Sender/Organization"))


def _url(doc: Dict[str, Any]) -> str:
    return _clean(doc.get("citation_url"))


def format_in_text_citation(doc: Dict[str, Any], style: str) -> str:
    """
    Return a short in-text citation string.
    - APA / Chicago author-date: (Author, Year)
    - MLA: (Author) (page not supported without page data)
    Fallback to (Title).
    """
    style = (style or "apa").lower()
    author = _first_author(_clean(doc.get("citation_author")))
    year = _year(doc)
    title = _title(doc)

    if style in ("apa", "chicago_author_date"):
        if author and year:
            return f"({author}, {year})"
        if author:
            return f"({author}, n.d.)"
        if year:
            return f"({title}, {year})"
        return f"({title})"

    if style in ("mla",):
        if author:
            return f"({author})"
        return f"({title})"

    # Chicago notes-biblio generally uses footnotes instead of in-text;
    # still return something stable if requested.
    if style in ("chicago_notes_biblio",):
        if author and year:
            return f"({author}, {year})"
        if author:
            return f"({author})"
        return f"({title})"

    # Unknown style: best-effort.
    if author and year:
        return f"({author}, {year})"
    if author:
        return f"({author})"
    return f"({title})"


def format_bibliography_entry(doc: Dict[str, Any], style: str) -> str:
    """
    Return a single bibliography/references entry line.
    This is best-effort, not a full style-guide implementation.
    """
    style = (style or "apa").lower()
    author = _clean(doc.get("citation_author"))
    year = _year(doc)
    title = _title(doc)
    publisher = _publisher(doc)
    url = _url(doc)
    accessed = _clean(doc.get("citation_accessed"))
    container = _clean(doc.get("citation_container"))

    parts = []

    if style == "apa":
        if author:
            parts.append(f"{author}.")
        if year:
            parts.append(f"({year}).")
        parts.append(f"{title}.")
        if container:
            parts.append(f"{container}.")
        if publisher:
            parts.append(f"{publisher}.")
        if url:
            parts.append(url)
        return " ".join([p for p in parts if p]).strip()

    if style == "mla":
        if author:
            parts.append(f"{author}.")
        parts.append(f"\"{title}.\"")
        if container:
            parts.append(f"{container},")
        if publisher:
            parts.append(f"{publisher},")
        if year:
            parts.append(f"{year}.")
        if url:
            parts.append(url + ".")
        if accessed:
            parts.append(f"Accessed {accessed}.")
        return " ".join([p for p in parts if p]).strip()

    if style in ("chicago_author_date", "chicago_notes_biblio"):
        if author:
            parts.append(f"{author}.")
        if year:
            parts.append(f"{year}.")
        parts.append(f"\"{title}.\"")
        if container:
            parts.append(f"{container}.")
        if publisher:
            parts.append(f"{publisher}.")
        if url:
            parts.append(url + ".")
        return " ".join([p for p in parts if p]).strip()

    # Unknown style
    if author:
        parts.append(author)
    if year:
        parts.append(year)
    parts.append(title)
    if url:
        parts.append(url)
    return " - ".join([p for p in parts if p]).strip()


def format_footnote(doc: Dict[str, Any], style: str) -> str:
    """Return a footnote/endnote string (primarily for Chicago notes-biblio)."""
    style = (style or "chicago_notes_biblio").lower()
    author = _clean(doc.get("citation_author"))
    year = _year(doc)
    title = _title(doc)
    publisher = _publisher(doc)
    url = _url(doc)
    accessed = _clean(doc.get("citation_accessed"))

    if style != "chicago_notes_biblio":
        # If asked for footnotes in another style, best-effort.
        base = format_bibliography_entry(doc, style)
        return base

    parts = []
    if author:
        parts.append(author)
    parts.append(f"\"{title}\"")
    if publisher:
        parts.append(publisher)
    if year:
        parts.append(year)
    if url:
        parts.append(url)
    if accessed:
        parts.append(f"accessed {accessed}")
    return ", ".join([p for p in parts if p]).strip() + "."


def build_citation_sources_block(docs_by_filename: Dict[str, Dict[str, Any]], style: str, output: str) -> str:
    """
    Build a prompt-ready block describing how to cite sources.
    """
    style = (style or "apa").lower()
    output = (output or "in_text_and_refs").lower()

    lines = []
    lines.append("CITATION REQUIREMENTS:")
    lines.append(f"- Style: {style}")
    lines.append(f"- Output mode: {output}")
    if output in ("in_text_and_refs", "both"):
        lines.append("- Use in-text citations when referencing a source, and include a References/Bibliography section at the end.")
    if output in ("footnotes", "both"):
        lines.append("- Use numbered footnotes/endnotes when referencing a source, and include a Bibliography section at the end.")

    lines.append("")
    lines.append("SOURCES (use these for citations):")
    for filename, meta in docs_by_filename.items():
        in_text = format_in_text_citation(meta, style)
        bib = format_bibliography_entry(meta, style)
        foot = format_footnote(meta, style)
        lines.append(f"- File: {filename}")
        lines.append(f"  - In-text: {in_text}")
        lines.append(f"  - Bibliography: {bib}")
        lines.append(f"  - Footnote: {foot}")
    return "\n".join(lines).strip() + "\n"


def docs_by_filename_from_library(filenames: list[str]) -> Dict[str, Dict[str, Any]]:
    """Load citation-relevant metadata from document_metadata.json for the given filenames."""
    try:
        import json
        from backend_core import config

        if not config.METADATA_JSON.exists():
            return {}
        with open(config.METADATA_JSON, "r", encoding="utf-8") as f:
            docs = json.load(f) or []
        by_name = {d.get("Filename"): d for d in docs if isinstance(d, dict) and d.get("Filename")}
        out: Dict[str, Dict[str, Any]] = {}
        for fn in filenames:
            if fn in by_name:
                out[fn] = by_name[fn]
            else:
                out[fn] = {"Filename": fn, "citation_title": fn}
        return out
    except Exception:
        # Best-effort; avoid crashing generation.
        return {fn: {"Filename": fn, "citation_title": fn} for fn in filenames}
