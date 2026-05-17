"""Architecture diagram (cloud / serverless flow) for FishFlow.

Generates `architecture-cloud.png` next to this script using the `diagrams`
Python library (https://diagrams.mingrammer.com/) with official AWS icons.

Run:
    pip install diagrams         # requires graphviz binary on $PATH
    python3 architecture-cloud.py

Edit the Python source to tweak labels, add nodes, or change layout.
Re-run to regenerate the PNG. The source is the canonical artifact;
the PNG is derived.
"""
from pathlib import Path

from diagrams import Diagram, Edge, Cluster
from diagrams.aws.compute import Lambda, Fargate
from diagrams.aws.network import CloudFront, APIGateway
from diagrams.aws.storage import S3
from diagrams.aws.security import Cognito
from diagrams.aws.ml import Bedrock
from diagrams.onprem.client import User
from diagrams.saas.analytics import Stitch  # generic SaaS icon for ElectricityMap

OUT = Path(__file__).with_suffix("")  # writes architecture-cloud.png

graph_attr = {
    "bgcolor": "#F5F1E8",
    "pad": "0.8",
    "nodesep": "0.7",
    "ranksep": "1.1",
    "fontsize": "20",
    "fontname": "Helvetica",
    "fontcolor": "#1F2E3D",
    "labelloc": "t",
    "label": "FishFlow architecture\\n"
             "Nothing runs until a fishway needs a verdict",
}
node_attr = {
    "fontsize": "12",
    "fontname": "Helvetica",
    "fontcolor": "#1F2E3D",
}
edge_attr = {
    "color": "#7A8A9C",
    "fontsize": "11",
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
    user = User("User")

    with Cluster(
        "Always on (idles at zero cost)",
        graph_attr={
            "bgcolor": "#EFEADD",
            "fontcolor": "#7A8A9C",
            "color": "#D8D1BE",
        },
    ):
        cdn = CloudFront("CloudFront")
        cognito = Cognito("Cognito\n(JWT auth)")
        api_gw = APIGateway("HTTP API")
        api_lambda = Lambda("upload_url\n+ result")
        s3_in = S3("inputs/")

    with Cluster(
        "Transient (runs ~2 min, then gone)",
        graph_attr={
            "bgcolor": "#FBEFE7",
            "fontcolor": "#B85C38",
            "color": "#B85C38",
            "style": "dashed",
            "penwidth": "2",
        },
    ):
        router = Lambda("Router Lambda")
        fargate = Fargate("Fargate task\n(CFD pipeline)")
        bedrock = Bedrock("Bedrock\n(Sonnet 4.5)")

    emap = Stitch("ElectricityMap\n(live grid CO₂)")
    s3_out = S3("outputs/\n(PDF + verdict)")

    # Main flow (left to right)
    user >> Edge() >> cdn >> api_gw >> api_lambda >> s3_in
    cognito >> Edge(label="validates JWT", style="dashed") >> api_gw

    s3_in >> Edge(label="S3 event", color="#B85C38") >> router
    router >> Edge(label="live CO₂", style="dotted") >> emap
    router >> Edge(color="#B85C38") >> fargate
    fargate >> Edge(label="Sonnet 4.5") >> bedrock
    fargate >> Edge(color="#B85C38") >> s3_out
