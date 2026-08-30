"""
Generates the BookHaven AWS architecture diagram for COIT20260 Assessment 2.
Run: python3 build_diagram.py  -> produces bookhaven-architecture.png
"""

from diagrams import Diagram, Cluster, Edge
from diagrams.aws.network import (
    VPC, ELB, InternetGateway, NATGateway, Route53,
)
from diagrams.aws.compute import EC2AutoScaling, EC2
from diagrams.aws.database import RDS
from diagrams.aws.security import IAMRole
from diagrams.aws.management import (
    Cloudwatch, SystemsManagerParameterStore,
)
from diagrams.aws.general import Users, InternetAlt1
from diagrams.aws.integration import SNS
from diagrams.aws.compute import LambdaFunction

graph_attr = {
    "fontsize": "34",
    "fontname": "Helvetica",
    "bgcolor": "white",
    "pad": "0.5",
    "splines": "ortho",
    "nodesep": "1.7",
    "ranksep": "1.2",
    "dpi": "200",
}
node_attr = {
    "fontsize": "20",
    "fontname": "Helvetica",
    "width": "1.3",
    "height": "1.3",
    "fixedsize": "true",
}
edge_attr = {"fontsize": "18", "fontname": "Helvetica"}

with Diagram(
    "BookHaven: AWS Proof-of-Concept Architecture",
    filename="/mnt/user-data/outputs/diagram/bookhaven-architecture",
    show=False,
    direction="TB",
    graph_attr=graph_attr,
    node_attr=node_attr,
    edge_attr=edge_attr,
    outformat="png",
):
    users = Users("Customers &\nstaff (internet)")

    with Cluster("AWS Cloud: us-east-1", graph_attr={"fontsize": "22", "fontname": "Helvetica"}):
        igw = InternetGateway("Internet\nGateway")

        with Cluster("VPC 10.0.0.0/16", graph_attr={"fontsize": "20", "fontname": "Helvetica"}):

            with Cluster("Public subnets (2 AZs)", graph_attr={"fontsize": "18", "fontname": "Helvetica"}):
                alb = ELB("Application\nLoad Balancer")
                nat = NATGateway("NAT Gateway")

            with Cluster("Private app subnets (2 AZs)", graph_attr={"fontsize": "18", "fontname": "Helvetica"}):
                asg = EC2AutoScaling(
                    "Auto Scaling Group\nEC2 t3.micro\nmin 2 / max 4"
                )

            with Cluster("Isolated DB subnets (2 AZs)\nno internet route", graph_attr={"fontsize": "18", "fontname": "Helvetica"}):
                rds = RDS("RDS MySQL 8\ndb.t3.micro\nsingle-AZ")

            with Cluster("Config & monitoring", graph_attr={"fontsize": "18", "fontname": "Helvetica"}):
                ssm = SystemsManagerParameterStore(
                    "SSM Parameter Store\nDB config +\nSecureString password"
                )
                lam = LambdaFunction("Lambda\n(writes password)")
                cw = Cloudwatch("CloudWatch\nAlarms")
                sns = SNS("SNS\nnotifications")

            role = IAMRole("LabRole /\nLabInstanceProfile")

        users >> Edge(label="  HTTP :80", color="#D85A30") >> igw
        igw >> Edge(color="#D85A30") >> alb
        alb >> Edge(label="  HTTP :8080", color="#185FA5") >> asg
        asg >> Edge(label="  MySQL :3306", color="#3B6D11") >> rds
        asg >> Edge(label="  reads config", style="dashed", color="#5F5E5A") >> ssm
        lam >> Edge(style="dashed", color="#5F5E5A") >> ssm
        asg >> Edge(label="  outbound only", color="#854F0B") >> nat >> igw
        asg << Edge(style="dotted", color="#888780") << role
        cw >> Edge(color="#993556") >> sns
        asg >> Edge(style="dotted", color="#888780") >> cw

print("Diagram written to bookhaven-architecture.png")
