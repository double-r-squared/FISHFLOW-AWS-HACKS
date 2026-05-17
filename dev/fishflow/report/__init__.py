"""PDF report generation — turns the Biology verdict + plates into a deliverable.

Pure rendering: takes the structured outputs from prior pipeline steps
(translator JSON, biology JSON, plate PNGs) and renders an HTML template
via Jinja2, then converts to PDF via WeasyPrint.

Templates live in `knowledge/agents/report/templates/`. Each template is a
single .html.j2 file with embedded CSS (WeasyPrint supports modern CSS3).
"""

from fishflow.report.builder import ReportBuilder, ReportInput

__all__ = ["ReportBuilder", "ReportInput"]
