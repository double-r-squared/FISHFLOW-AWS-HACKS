"""Subtask 20 verification helper.
Prints API Gateway v2 routes for the deployed HttpApi so we can confirm
that OPTIONS preflight is exempt from the JWT authorizer
(CorsConfiguration on AWS::Serverless::HttpApi auto-injects
OPTIONS routes with AuthorizationType=NONE).
Run: python3 deploy/scripts/_check_routes.py
"""
import boto3

API_ID = "8o98116mze"
REGION = "us-west-2"


def main() -> None:
    c = boto3.client("apigatewayv2", region_name=REGION)
    r = c.get_routes(ApiId=API_ID)
    for it in r.get("Items", []):
        print(
            it.get("RouteKey"),
            "| auth=",
            it.get("AuthorizationType"),
            "| target=",
            it.get("Target", ""),
        )


if __name__ == "__main__":
    main()
