"""Report builder — assembles inputs from prior pipeline steps into a PDF.

Reads the structured JSON outputs from translator + biology, plus the rendered
plate PNGs, and produces a single PDF report. Templates are HTML+CSS rendered
through Jinja2 then converted to PDF by WeasyPrint.

The HTML template lives in `knowledge/agents/report/templates/default.html.j2`
and can be customized per audience (e.g. an executive-summary variant) without
touching this code.
"""

from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape


REPO_ROOT = Path(__file__).parent.parent.parent
DEFAULT_TEMPLATE_DIR = REPO_ROOT / "knowledge" / "agents" / "report" / "templates"
DEFAULT_SOURCES_MD = REPO_ROOT / "docs" / "sources.md"


def _llm_markdown_to_html(text):
    """Subtask 33 (D8): narrow markdown → HTML converter for LLM prose.

    The biology agent emits two forms of markdown formatting in
    ``summary`` / ``recommendations`` / ``limitations`` strings:

      * ``**bold**`` (e.g. on parameter targets like ``**3.872**`` or
        emphasised labels like ``**Caveat**``);
      * `` `inline-code` `` (e.g. metric paths like
        ``metrics.patches.outlet.velocity_magnitude.mean``).

    Without a converter, Jinja's autoescape renders the raw asterisks and
    backticks literally in the PDF, which reads wrong. We deliberately
    avoid pulling in a full ``markdown`` package — the LLM-prose surface
    is small and the two forms above are well-defined; a tiny regex pass
    keeps the dependency footprint flat. If the LLM starts emitting more
    markdown forms (lists, links, headings), promote to the ``markdown``
    package per spec deliverable 8 fallback.

    Returns an :class:`~jinja2.Markup` instance so the template can use
    ``{{ value | llm_md }}`` without a trailing ``| safe`` — Jinja treats
    Markup as already-escaped output. Non-string input passes through
    unchanged so this filter is safe to apply to optional fields.
    """
    if text is None:
        return ""
    if not isinstance(text, str):
        return text
    import html as _html
    from markupsafe import Markup
    escaped = _html.escape(text, quote=False)
    # Inline code first so ** inside a code span doesn't trigger bold.
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped, flags=re.S)
    return Markup(escaped)


def _build_references_listing(
    sources: dict[str, dict],
    cited_sources: list[str],
) -> list[dict]:
    """Subtask 33 (D7): full bibliography per report.

    Returns a list of ``{id, citation, url, cited}`` dicts covering every
    source registered in ``docs/sources.md`` (active section). Cited-this-run
    entries appear first in driver-encounter order; uncited entries follow
    alphabetically with ``cited=False`` so the template can flag them.

    Identifiers that appear in driver source attributions but aren't in the
    parsed sources map (e.g., dead/orphaned IDs) still get an entry with
    ``citation=None`` so the template's lint-style note path renders.
    """
    listing: list[dict] = []
    seen: set[str] = set()
    for sid in cited_sources:
        src = sources.get(sid) or {}
        listing.append({
            "id": sid,
            "citation": src.get("citation"),
            "url": src.get("url"),
            "cited": True,
        })
        seen.add(sid)
    for sid in sorted(sources.keys()):
        if sid in seen:
            continue
        src = sources[sid]
        listing.append({
            "id": sid,
            "citation": src.get("citation"),
            "url": src.get("url"),
            "cited": False,
        })
    return listing


_PLATE_PAGE_GROUPS: tuple[tuple[str, ...], ...] = (
    # Page 1 — flow-context pair: streamlines + TKE (quiver dropped 2026-05-09).
    ("velocity_with_streamlines.png", "tke_contour.png"),
    # Page 2 — three biology colormaps stacked (subtask 33 D5).
    ("pocket_compatibility.png", "jet_compatibility.png", "outlet_attraction.png"),
    # Page 3 — driver-failure overlay (when localizable failures exist).
    ("driver_failures.png",),
)


def _collect_wall_clock_timings(
    case_dir: Path,
    translator_json: dict,
    biology_json: dict,
    run_timestamp: str | None,
) -> list[dict]:
    """Gather per-step wall-clock timing entries for the §Wall-clock summary.

    smoke_test.sh writes ``logs/<step>/<run_timestamp>_<step>_timing.json``
    after each step lands. ``run_timestamp`` is the pipeline's shared
    file-prefix timestamp (passed in by run_report.py from the translator
    JSON's filename). LLM steps additionally carry ``duration_seconds``
    inside their own JSON log — surfaced as the ``llm_seconds`` field so
    the report can show "total step wall vs LLM-bound portion."

    Returns a list of dicts ordered translate → mesh → solve → render →
    assess → report. Steps without a timing file render with
    ``wall_clock_seconds = None`` (e.g., older runs predating the timing
    instrumentation, or agent-only invocations that bypassed smoke_test.sh).
    Returns [] when no run_timestamp is supplied.
    """
    steps = ["translate", "mesh", "solve", "render", "assess", "report"]
    if not run_timestamp:
        return []
    run_ts = run_timestamp

    out: list[dict] = []
    for step in steps:
        timing_path = REPO_ROOT / "logs" / step / f"{run_ts}_{step}_timing.json"
        wall_clock = None
        if timing_path.is_file():
            try:
                d = json.loads(timing_path.read_text())
                wall_clock = d.get("wall_clock_seconds")
            except Exception:
                wall_clock = None
        # LLM-bound portion for the two LLM steps
        llm_seconds = None
        if step == "translate" and isinstance(translator_json, dict):
            llm_seconds = translator_json.get("llm", {}).get("duration_seconds")
        elif step == "assess" and isinstance(biology_json, dict):
            llm_seconds = biology_json.get("llm", {}).get("duration_seconds")
        out.append({
            "step": step,
            "wall_clock_seconds": wall_clock,
            "llm_seconds": llm_seconds,
        })
    return out


def _group_plates_into_pages(plates: list[dict]) -> list[list[dict]]:
    """Subtask 33 (D5): bucket the rendered plates into the canonical page
    groups defined by ``_PLATE_PAGE_GROUPS``. Plates that aren't in any group
    fall through into a final remainder page (paired in twos) so a new plate
    added to the catalog without an explicit group still renders.

    Each plate dict has the shape produced by ``_collect_plates`` —
    ``{"name", "filename", "caption", "data_uri"}``.
    """
    by_filename = {p.get("filename"): p for p in plates}
    pages: list[list[dict]] = []
    used: set[str] = set()
    for group in _PLATE_PAGE_GROUPS:
        page = [by_filename[fname] for fname in group if fname in by_filename]
        if page:
            pages.append(page)
            used.update(group)
    leftovers = [p for p in plates if p.get("filename") not in used]
    for i in range(0, len(leftovers), 2):
        pages.append(leftovers[i : i + 2])
    return pages


def _source_id(raw: str | None) -> str:
    """Extract the short AUTHOR-YEAR identifier from a threshold's source string.

    Handles:
        "Bell-1991 §6 Exhibit A p.6.3 + §34 p.34.4" → "Bell-1991"
        "NMFS-2023 §5.9.2.3.3 p.82"                → "NMFS-2023"
        "Tritico-Cotel-2010"                        → "Tritico-Cotel-2010"
        "engineering-convention"                    → "engineering-convention"
        ""                                          → ""
    """
    if not raw:
        return ""
    return raw.split()[0].rstrip(".,;:")


def _parse_sources_md(sources_md: Path) -> dict[str, dict]:
    """Parse `docs/sources.md` into {source_id: {citation, url}} mapping.

    The file uses `### {SOURCE-ID}` headers followed by `**{Citation}**`.
    URL or DOI is extracted from the first `https://` or `doi.org/` substring
    in the section's body. Output is consumed by the report template's
    References section to render full author-year-style citations linked
    from the threshold table source column.
    """
    if not sources_md or not sources_md.is_file():
        return {}
    text = sources_md.read_text(encoding="utf-8")
    out: dict[str, dict] = {}
    # Match ### SOURCE-ID followed by **citation** ... up to next ### or ## or end
    section_re = re.compile(
        r"^###\s+(?P<id>[A-Za-z][\w-]+)\s*\n+\*\*(?P<citation>[^*]+)\*\*"
        r"(?P<rest>.*?)(?=^###\s|^##\s|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    url_re = re.compile(r"(https?://\S+)")
    # DOI pattern fallback: "DOI: 10.xxxx/yyyyy" or bare "10.xxxx/yyyyy"
    # in a place that looks like a citation. Synthesised into a doi.org URL.
    doi_re = re.compile(r"(?:DOI[:\s]+|doi[:\s]+)(10\.\d{4,9}/[\S]+)")
    for m in section_re.finditer(text):
        sid = m.group("id").strip()
        citation = " ".join(m.group("citation").split())  # collapse whitespace
        rest = m.group("rest")
        url_match = url_re.search(rest)
        # Also check the citation itself for a DOI (Brett-1964 / 1965 /
        # Tritico-Cotel-2010 / Neitzel-2004 carry their DOI in the bold
        # citation block rather than in a separate URL bullet).
        url = None
        if url_match:
            url = url_match.group(1).rstrip(").,;:")
        else:
            doi_match = doi_re.search(citation) or doi_re.search(rest)
            if doi_match:
                doi = doi_match.group(1).rstrip(").,;:")
                url = f"https://doi.org/{doi}"
        out[sid] = {
            "id": sid,
            "citation": citation,
            "url": url,
        }
    return out


@dataclass(frozen=True)
class ReportInput:
    """Bundle of artifacts the report renders from."""
    translator_json: dict           # parsed contents of logs/translate/<ts>_translate.json
    biology_json: dict              # parsed contents of logs/assess/<ts>_assess.json
    plates_dir: Path                # contains velocity_contour.png, etc.
    case_dir: Path                  # the OpenFOAM case directory
    # Optional pipeline run_timestamp (the FILE-PREFIX timestamp shared
    # by every per-step log this run wrote — distinct from the JSON's
    # internal `timestamp` field which records when each step *finished*).
    # Used to locate per-step `_timing.json` files for the wall-clock
    # summary. None → wall-clock summary renders blank (older runs).
    run_timestamp: str | None = None


@dataclass(frozen=True)
class ReportOutput:
    pdf_path: Path
    html_path: Path                 # intermediate HTML (handy for debugging)
    n_plates_embedded: int
    cost_summary_usd: float | None  # sum of LLM costs across the pipeline


class ReportBuilder:
    def __init__(
        self,
        template_dir: Path | None = None,
        template_name: str = "default.html.j2",
        sources_md: Path | None = None,
    ):
        self.template_dir = Path(template_dir) if template_dir else DEFAULT_TEMPLATE_DIR
        if not self.template_dir.is_dir():
            raise FileNotFoundError(f"template dir not found: {self.template_dir}")
        self._env = Environment(
            loader=FileSystemLoader(str(self.template_dir)),
            autoescape=select_autoescape(["html"]),
        )
        # Subtask 25: register `source_id` filter so the threshold table can
        # render short AUTHOR-YEAR stubs (e.g., "Bell-1991 §6 Exhibit A p.6.3"
        # → "Bell-1991") that link to anchored entries in the References
        # section at the end of the report.
        self._env.filters["source_id"] = _source_id
        # Subtask 33 (D8): render LLM-emitted markdown formatting (`**bold**`
        # and `` `inline-code` ``) as HTML. Applied via `{{ value | llm_md }}`
        # only on LLM-prose fields (summary / recommendations / limitations).
        self._env.filters["llm_md"] = _llm_markdown_to_html
        self.template_name = template_name
        self.sources_md = Path(sources_md) if sources_md else DEFAULT_SOURCES_MD

    def build(self, input_data: ReportInput, output_pdf: Path) -> ReportOutput:
        """Render input → HTML → PDF."""
        # WeasyPrint resolves relative image paths against the HTML's location;
        # we'll inline the images as data URIs to dodge that headache entirely.
        plates = self._collect_plates(input_data.plates_dir)

        translator_cost = input_data.translator_json.get("llm", {}).get("cost_usd")
        biology_cost = input_data.biology_json.get("llm", {}).get("cost_usd")
        total_cost = None
        if translator_cost is not None or biology_cost is not None:
            total_cost = (translator_cost or 0) + (biology_cost or 0)

        # Subtask 25: load source-citation registry + collect cited IDs from
        # this report's drivers so the References section can render
        # author-year stubs that link to full citations.
        sources = _parse_sources_md(self.sources_md)
        cited_sources = self._collect_cited_sources(
            input_data.biology_json.get("verdict", {}).get("drivers", []),
        )

        # Subtask 33 (D5): page grouping for the catalog. Page 1 keeps the
        # flow-context pair (streamlines + quiver). Page 2 stacks the three
        # biology colormaps (pocket + jet + outlet attraction). Page 3 keeps
        # turbulence + driver-failure overlay. Plates not in any group fall
        # through into a final "remainder" page-pair so a future catalog
        # addition is still rendered (rather than silently dropped).
        plate_pages = _group_plates_into_pages(plates)

        # Subtask 33 (D7): References section now lists every active source
        # in `docs/sources.md`, not just the ones cited by drivers in this
        # run. Entries that weren't cited by any driver in this report are
        # flagged with a `cited` flag so the template can append a
        # "(not directly cited in this run)" note. Order: cited first
        # (preserving driver-order via `cited_sources`), then uncited
        # alphabetical so the bibliography reads top-down by relevance.
        references_listing = _build_references_listing(sources, cited_sources)

        # Subtask 47 surfaced: load the STL-measured geometric_descriptors so
        # the report template can show slot widths alongside CFD stats.
        # Defensive: pre-47 case_dirs without descriptors render fine (template
        # checks for None).
        geometric_descriptors = None
        descriptors_path = Path(input_data.case_dir) / "geometric_descriptors.json"
        if descriptors_path.is_file():
            try:
                geometric_descriptors = json.loads(descriptors_path.read_text())
            except Exception:
                geometric_descriptors = None

        # Wall-clock per step. smoke_test.sh writes
        # `logs/<step>/<run_timestamp>_<step>_timing.json` after each step;
        # the report builder gathers them by matching the translate JSON's
        # `run_timestamp` (== the pipeline's shared timestamp). Steps without
        # timing files (older runs, agent-only invocations) render as blank
        # rows. LLM steps' `duration_seconds` from their JSON logs is shown
        # alongside as a separate column for translate / assess.
        wall_clock_steps = _collect_wall_clock_timings(
            input_data.case_dir, input_data.translator_json,
            input_data.biology_json, input_data.run_timestamp,
        )

        context = {
            "generated_at": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M UTC"),
            "translator": input_data.translator_json,
            "biology": input_data.biology_json,
            "plates": plates,
            "plate_pages": plate_pages,
            "case_dir": str(input_data.case_dir),
            "total_cost_usd": total_cost,
            "sources": sources,
            "cited_sources": cited_sources,
            "references_listing": references_listing,
            "geometric_descriptors": geometric_descriptors,
            "wall_clock_steps": wall_clock_steps,
        }

        template = self._env.get_template(self.template_name)
        html_content = template.render(**context)

        output_pdf = Path(output_pdf)
        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        html_path = output_pdf.with_suffix(".html")
        html_path.write_text(html_content, encoding="utf-8")

        # Lazy import — weasyprint is heavy and we want render-module tests to
        # work without it (PDF rendering is its own concern)
        from weasyprint import HTML
        HTML(string=html_content).write_pdf(str(output_pdf))

        return ReportOutput(
            pdf_path=output_pdf,
            html_path=html_path,
            n_plates_embedded=len(plates),
            cost_summary_usd=total_cost,
        )

    def _collect_cited_sources(self, drivers: list[dict]) -> list[str]:
        """Extract the unique short source IDs cited by drivers in this report.

        Preserves first-occurrence order (so the References section reads
        in the order the drivers appear in the threshold table).
        """
        seen: list[str] = []
        for d in drivers:
            sid = _source_id(d.get("threshold_source"))
            if sid and sid not in seen:
                seen.append(sid)
        return seen

    def _collect_plates(self, plates_dir: Path) -> list[dict]:
        """Return a list of {name, caption, data_uri} dicts for plates that exist."""
        import base64
        plates_dir = Path(plates_dir)
        # Layout reordered 2026-05-08 per Nate's request — pair plates so each
        # 2-per-page stacking gives engineers a coherent visual grouping:
        #
        #   Page 1: streamlines (top) + vector quiver (bottom)
        #     — flow-direction views, full-width each
        #   Page 2: zone overlay (top) + driver-failures overlay (bottom)
        #     — both are spatial-region overlays
        #   Page 3: fish-compatibility colormap (top) + TKE contour (bottom)
        #     — both are per-cell field colormaps
        #
        # Subtask 21's combined `velocity_paths.png` (side-by-side streamlines
        # + quiver) was readable on its own page but at half-page-height (one
        # of two stacked) the side-by-side packing squeezed each panel to ~40%
        # page width and broke axis-label readability. Splitting back into
        # separate plates and stacking them gives each panel full page width.
        # The standalone PNGs were already produced by `render_all_plates` —
        # subtask 21's catalog change only dropped them from the catalog;
        # the renderers were untouched — so this catalog reordering needs no
        # render-code changes.
        # Subtask 33: concise 1-2 sentence captions. Educational background
        # (colormap mechanics, threshold derivations) lives in the
        # design-guidance docs. Plate captions name the biological question
        # and key reading instructions only.
        catalog = [
            ("velocity_with_streamlines.png",
             "Flow streamlines over velocity magnitude. Bright regions are fast "
             "flow; streamlines trace water paths through the geometry."),
            ("pocket_compatibility.png",
             "Pocket-rest compatibility: per-cell suitability as resting habitat. "
             "Black lassos enclose strong-resting cells (V well below threshold "
             "and clear of walls); each closed loop is one usable resting region."),
            ("jet_compatibility.png",
             "Jet compatibility (sustainable-swim check). Stream cells colored by "
             "velocity; colorbar ticks at sustained_swim_max (green), "
             "design_max_in_slot (yellow), burst_swim_max (red). See the "
             "thresholds table below for the active numeric values."),
            ("outlet_attraction.png",
             "Outlet attraction (entrance from the fish's perspective): rotated "
             "near-outlet slice, flow top-to-bottom. Diverging colormap peaks "
             "green between outlet_attraction.velocity_min_mps and "
             "design_max_in_slot; red on either extreme. Contour edges show "
             "attraction_width_m. See the thresholds table below for active "
             "numeric values."),
            ("tke_contour.png",
             "Turbulent kinetic energy. Bright regions show high turbulence; "
             "sustained exposure above the species threshold can disorient fish."),
            ("driver_failures.png",
             "Driver-failure overlay: opaque regions show cells violating each "
             "failed rule's spatial threshold. Cross-references the verdict by "
             "showing where each driver is reacting."),
        ]
        plates = []
        for filename, caption in catalog:
            path = plates_dir / filename
            if not path.is_file():
                continue
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            plates.append({
                "name": path.stem,
                # Subtask 33 (D5): keep the catalog filename so the page
                # grouper can bucket plates by their canonical file name.
                "filename": filename,
                "caption": caption,
                "data_uri": f"data:image/png;base64,{data}",
            })
        return plates
