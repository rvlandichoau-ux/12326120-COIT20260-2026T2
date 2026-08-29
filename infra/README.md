# BookHaven AWS infrastructure

Single CloudFormation template that builds the whole proof-of-concept in one step.
Rebuilding from scratch takes about 12 to 15 minutes, most of it waiting for RDS.

## What the stack creates

| Layer | Resources |
| --- | --- |
| Network | VPC 10.0.0.0/16, 2 public subnets, 2 private app subnets, 2 isolated DB subnets across two AZs, Internet Gateway, one NAT Gateway |
| Security | Three chained security groups: ALB (80 from internet), App (8080 from ALB only), DB (3306 from App only). IMDSv2 enforced. No SSH port opened; use Session Manager |
| Data | RDS MySQL 8, db.t3.micro, 20 GB gp2, encrypted at rest, not publicly accessible, daily backup |
| Config | SSM Parameter Store: /bookhaven/db/host, /name, /username (String) and /password (SecureString via a Lambda custom resource) |
| Compute | Launch template (latest Amazon Linux 2023, LabInstanceProfile) and Auto Scaling group min 2 / desired 2 / max 4 across both private app subnets, ELB health checks |
| Traffic | Internet-facing Application Load Balancer, target group on port 8080, health check /health |
| Scaling | Target tracking policy at 50 percent average CPU |
| Monitoring | SNS topic, high CPU alarm, unhealthy host alarm, optional email subscription |
| Edge (optional) | CloudFront distribution with HTTPS in front of the ALB (`EnableCloudFront=true`) |

## Deploy from the AWS console

1. Start the sandbox, open the AWS console, confirm the region is N. Virginia (us-east-1).
2. CloudFormation > Create stack > With new resources (standard).
3. Choose **Upload a template file**, select `bookhaven-stack.yaml`, Next.
4. Stack name: `bookhaven`. Enter a `DBPassword` (8 to 41 characters, letters, digits and `!#$%^&*()_+=-`). Leave everything else at the defaults for the first deploy. Next.
5. On the options page, leave defaults. Next.
6. Tick the acknowledgement about IAM capabilities if shown, then **Submit**.
7. Watch the Events tab. Expect `CREATE_COMPLETE` in 12 to 15 minutes.
8. Open the **Outputs** tab and click `ApplicationURL`. Allow 2 to 3 more minutes after CREATE_COMPLETE for the first instances to finish bootstrapping and pass health checks.

## Deploy from CloudShell (faster to repeat each session)

Upload the template to CloudShell (Actions > Upload file), then:

```
aws cloudformation deploy \
  --stack-name bookhaven \
  --template-file bookhaven-stack.yaml \
  --parameter-overrides DBPassword='YourStrongPassword1' \
  --capabilities CAPABILITY_IAM

aws cloudformation describe-stacks --stack-name bookhaven \
  --query "Stacks[0].Outputs" --output table
```

## Verifying the design requirements

| Requirement | How to show it |
| --- | --- |
| Load balanced | Refresh the app; the footer instance ID alternates between two instances |
| Highly available | Terminate one instance in EC2; the app keeps serving from the other while the ASG launches a replacement |
| Scalable | Session Manager into an instance and run `stress-ng --cpu 2 --timeout 600`; the ASG scales to 3 or 4 within a few minutes, then back down |
| Secure | RDS shows Publicly accessible: No; DB security group only allows 3306 from the app SG; app SG only allows 8080 from the ALB SG; password is a SecureString in Parameter Store |
| Cost optimised | t3.micro and db.t3.micro, min 2 instances, single NAT, gp2 storage, whole stack deleted when not in use |
| High performing | Sub-second page loads under load; optional CloudFront for edge caching of static assets |

## Tear down

Delete the stack in CloudFormation (or `aws cloudformation delete-stack --stack-name bookhaven`).
The sandbox also wipes everything automatically at the end of each session.
