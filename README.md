# BookHaven, a load-balanced, auto-scaling web application on AWS

A small Flask and MySQL catalogue application deployed on AWS with a single CloudFormation template. The application is deliberately simple so the focus stays on the cloud architecture around it.

Built by Reinmar Von Landicho for COIT20260 Cloud Computing and Internet of Things for Smart Applications at CQUniversity (Assessment 2), using the AWS Academy sandbox in us-east-1.

![BookHaven architecture diagram](diagram/bookhaven-architecture.png)

## What this project demonstrates

| Requirement | How the design meets it |
| --- | --- |
| Load balanced | An internet-facing Application Load Balancer spreads traffic across two EC2 instances. Every page footer shows which instance and Availability Zone served the request. |
| Highly available web tier | An Auto Scaling group keeps at least two instances running across two private subnets in two Availability Zones and replaces any instance that fails its health check. |
| Scalable | A target tracking policy scales the group from 2 up to 4 instances at 50 percent average CPU, then back down. |
| Secure | Three chained security groups (ALB, app, database), no SSH port open (Session Manager only), IMDSv2 enforced, database in isolated subnets with no internet route, encrypted at rest, and the password stored as a SecureString in Parameter Store. |
| Observable | CloudWatch alarms for high CPU and unhealthy hosts publish to an SNS topic. |
| Reproducible | The whole environment is created and deleted from one template in about 12 to 15 minutes. |
| Cost aware | t3.micro and db.t3.micro, one NAT Gateway, minimum two instances, and the stack is deleted when not in use. |

## Technology

- **Application.** Python 3, Flask, PyMySQL, gunicorn, boto3
- **AWS.** CloudFormation, VPC, EC2 Auto Scaling, Application Load Balancer, RDS for MySQL 8, Systems Manager Parameter Store, Lambda (custom resource), CloudWatch, SNS, optional CloudFront
- **Operations.** systemd service started from EC2 user data, health checks at `/health` and `/health/db`

## Repository layout

| Path | Contents |
| --- | --- |
| `bookhaven/` | Flask application, templates, user data script and its own README |
| `infra/` | CloudFormation template and deployment instructions |
| `diagram/` | Architecture diagram (PNG and editable SVG source) |
| `docs/` | Troubleshooting write-up and 25 screenshots |

## Deploy it

Full steps are in [`infra/README.md`](infra/README.md). In short, from AWS CloudShell in us-east-1.

```
aws cloudformation deploy \
  --stack-name bookhaven \
  --template-file bookhaven-stack.yaml \
  --parameter-overrides DBPassword='YourStrongPassword1' \
  --capabilities CAPABILITY_IAM
```

Open the `ApplicationURL` output once the stack finishes. Delete the stack when you are done.

## Evidence it works

| Stack created | App served from an ALB | Scaling out under load | Alarms |
| --- | --- | --- | --- |
| ![CloudFormation stack complete](docs/screenshots/fig01-cfn-stack-complete.png) | ![BookHaven home page](docs/screenshots/fig17-app-home.png) | ![Auto Scaling activity log](docs/screenshots/fig-scaling-activity-log.png) | ![CloudWatch alarms](docs/screenshots/fig22-cloudwatch-alarms.png) |

## Debugging story

The first deployment returned a 504 from the load balancer with both targets unhealthy. The investigation moved from instance status checks and routing to the EC2 system log and ended at the application itself.

1. The application opened its database connection at import time, so a failure killed the gunicorn worker before it listened on port 8080. The health check never got a reply.
2. After making database initialisation lazy and keeping `/health` independent of the database, the real error surfaced as a readable 503 page.
3. The error was a missing `cryptography` package, which PyMySQL needs for the `caching_sha2_password` plugin that RDS for MySQL 8 uses by default.

The full timeline with screenshots is in [`docs/troubleshooting.md`](docs/troubleshooting.md).

## Design notes and limits

This is a proof of concept sized for a student sandbox.

- The database is a single-AZ db.t3.micro instance and there is one NAT Gateway, chosen to keep cost low. The web tier is highly available, the database tier is not.
- The next steps for a production version would be Multi-AZ RDS, a NAT Gateway per Availability Zone, HTTPS on the load balancer with an ACM certificate, and a deployment pipeline.

## Author

Reinmar Von Landicho, Master of Information Technology student at CQUniversity, Melbourne.
