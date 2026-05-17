"""Pipeline-stages diagram for FishFlow (six steps, two LLM calls).

Generates `architecture-pipeline.png` using the `diagrams` Python library.

Run:
    pip install diagrams         # requires graphviz binary on $PATH
    python3 architecture-pipeline.py
"""
from pathlib import Path

from diagrams import Diagram, Edge, Cluster
from diagrams.custom import Custom
from diagrams.generic.compute import Rack
from diagrams.programming.flowchart import Action, Document, Database, StartEnd

OUT = Path(__file__).with_suffix("")

graph_attr = {
    "bgcolor": "#F5F1E8",
    "pad": "0.6",
    "fontsize": "20",
    "fontname": "Helvetica",
    "fontcolor": "#1F2E3D",
    "labelloc": "t",
    "label": "FishFlow pipeline: six steps, two AI calls, one verdict\\n"
             "Deterministic engine · LLM narrates · LLM can't override pass/fail",
}
node_attr = {
    "fontsize": "12",
    "fontname": "Helvetica",
    "fontcolor": "#1F2E3D",
}
edge_attr = {
    "color": "#7A8A9C",
    "fontsize": "10",
    "fontname": "Helvetica",
    "fontcolor": "#7A8A9C",
}

with Diagram(
    "",
    show=False,
    filename=str(OUT),
    direction="LR",
    graph_attr=graph_attr,
    node_attr=node_attr,
    edge_attr=edge_attr,
):
    # Inputs
    stl = Document("sketch.stl")
    inputs_json = Document("input.json")

    # Six pipeline steps — LLM-driven steps highlighted via a sub-cluster
    with Cluster("Translate · LLM",
                 graph_attr={"bgcolor": "#FBEFE7", "color": "#B85C38",
                             "fontcolor": "#B85C38", "penwidth": "2"}):
        translate = Action("Sonnet 4.5\\nparams → OF case\\n~28 s")

    mesh = Action("2. Mesh\\nBYOM + OpenFOAM\\nblockMesh +\\nsnappyHexMesh\\n~25 s")

    solve = Action("3. Solve\\nfoamRun\\nRANS k-ω SST\\n~22 s")

    render = Action("4. Render\\nfoamToVTK +\\nmatplotlib\\n10 plate PNGs\\n~14 s")

    with Cluster("Assess · LLM",
                 graph_attr={"bgcolor": "#FBEFE7", "color": "#B85C38",
                             "fontcolor": "#B85C38", "penwidth": "2"}):
        assess = Action("Sonnet 4.5\\nverdict_engine +\\nLLM narrates\\n~21 s")

    report = Action("6. Report\\nJinja → WeasyPrint\\n~7 s")

    # Outputs
    pdf = Document("report.pdf\\n(regulator-grade)")
    assess_json = Database("assess.json\\n(structured verdict)")

    # Edges (linear pipeline)
    stl >> Edge() >> translate
    inputs_json >> Edge() >> translate

    translate >> Edge(label="case dir") >> mesh
    mesh >> Edge(label="mesh") >> solve
    solve >> Edge(label="VTK") >> render
    render >> Edge(label="plates + metrics") >> assess
    assess >> Edge(label="verdict") >> report

    report >> Edge() >> pdf
    assess >> Edge(style="dashed") >> assess_json
