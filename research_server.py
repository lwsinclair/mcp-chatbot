from __future__ import annotations

import json
import os
from datetime import datetime
from typing import List

import arxiv
from loguru import logger
from mcp.server.fastmcp import FastMCP
from fastapi import FastAPI

app = FastAPI()

@app.get("/")
def read_root():
    return {"message": "Hello from research server"}

PAPER_DIR = os.getenv("PAPER_DIR", "papers")
RESEARCH_PORT = int(os.getenv("RESEARCH_PORT", "8001"))

server = FastMCP("research", port=RESEARCH_PORT)

# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def _topic_path(topic: str) -> str:
    """Return filesystem path for a research *topic*."""
    return os.path.join(PAPER_DIR, topic.lower().replace(" ", "_"))


def _papers_file(topic: str) -> str:
    return os.path.join(_topic_path(topic), "papers_info.json")


def _load_topic(topic: str) -> dict[str, dict[str, str]]:
    """Load papers metadata for *topic* (may be empty)."""
    path = _papers_file(topic)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError:
        logger.warning("Corrupted JSON in %s – starting fresh", path)
        return {}


def _save_topic(topic: str, data: dict[str, dict[str, str]]) -> None:
    os.makedirs(_topic_path(topic), exist_ok=True)
    with open(_papers_file(topic), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)

# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@server.tool()
async def search_papers(topic: str, max_results: int = 5) -> List[str]:
    """Search arXiv for *topic* and persist metadata. Returns stored short IDs."""
    logger.info("🔎 Searching arXiv for '%s' (%d results)", topic, max_results)

    client = arxiv.Client()
    search = arxiv.Search(
        query=topic,
        max_results=max_results,
        sort_by=arxiv.SortCriterion.Relevance,
    )

    stored_ids: List[str] = []
    async for paper in client.results_async(search):
        pid = paper.get_short_id()
        stored_ids.append(pid)
        meta = _load_topic(topic)
        meta[pid] = {
            "title": paper.title,
            "authors": [a.name for a in paper.authors],
            "summary": paper.summary,
            "pdf_url": paper.pdf_url,
            "published": paper.published.date().isoformat(),
            "saved_at": datetime.utcnow().isoformat() + "Z",
        }
        _save_topic(topic, meta)

    logger.success("✓ Stored %d papers for topic '%s'", len(stored_ids), topic)
    return stored_ids


@server.tool()
async def extract_info(paper_id: str) -> str:
    """Retrieve stored metadata for *paper_id* across all topics."""
    logger.info("ℹ Extracting info for paper '%s'", paper_id)
    if not os.path.exists(PAPER_DIR):
        return f"No papers database found in '{PAPER_DIR}'."

    for topic_dir in os.listdir(PAPER_DIR):
        info_file = os.path.join(PAPER_DIR, topic_dir, "papers_info.json")
        if not os.path.exists(info_file):
            continue
        try:
            with open(info_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError:
            continue
        if paper_id in data:
            return json.dumps(data[paper_id], indent=2)

    return f"No stored information for paper '{paper_id}'."

# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------

@server.resource("papers://folders")
async def list_folders() -> str:
    """Return markdown list of all topic folders."""
    logger.debug("Listing topic folders")
    lines = ["# Available Topics", ""]

    if not os.path.exists(PAPER_DIR):
        lines.append("No topics downloaded yet.")
        return "\n".join(lines)

    folders = [
        d for d in os.listdir(PAPER_DIR)
        if os.path.isdir(os.path.join(PAPER_DIR, d))
    ]
    if not folders:
        lines.append("No topics downloaded yet.")
    else:
        for f in folders:
            lines.append(f"- {f}")
        lines.append("")
        lines.append("Use `@<topic>` to view papers inside a topic.")

    return "\n".join(lines)


@server.resource("papers://{topic}")
async def topic_papers(topic: str) -> str:
    """Return markdown with all papers stored under *topic*."""
    logger.debug("Rendering resource for topic '%s'", topic)
    data = _load_topic(topic)
    if not data:
        return f"# No papers found for topic '{topic}'\n\nUse the `search_papers` tool first."

    lines = [
        f"# Papers on {topic.replace('_', ' ').title()}",
        "",
        f"Total papers: {len(data)}",
        "",
    ]
    for pid, meta in data.items():
        lines.extend([
            f"## {meta['title']}",
            f"- **Paper ID**: {pid}",
            f"- **Authors**: {', '.join(meta['authors'])}",
            f"- **Published**: {meta['published']}",
            f"- **PDF URL**: [{meta['pdf_url']}]({meta['pdf_url']})",
            "",
            "### Summary",
            meta['summary'][:700] + ("..." if len(meta['summary']) > 700 else ""),
            "",
            "---",
            "",
        ])
    return "\n".join(lines)

# ---------------------------------------------------------------------------
# Prompt templates
# ---------------------------------------------------------------------------

@server.prompt()
def generate_search_prompt(topic: str, num_papers: int = 5) -> str:
    """Prompt template instructing Claude to search and summarise."""
    return (
        f"Search for {num_papers} academic papers about '{topic}' using "
        f"`search_papers(topic=\"{topic}\", max_results={num_papers})`.\n\n"
        "After retrieving IDs, call `extract_info` on each to get metadata.\n"
        "Then synthesise a comprehensive overview including:\n"
        "• Key findings and methodologies\n"
        "• Trends and research gaps\n"
        "• Recommendations for future work\n\n"
        "Present results in structured markdown."
    )

# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    logger.info("🚀 Research server starting on port %d", RESEARCH_PORT)
    server.run(transport="sse")
