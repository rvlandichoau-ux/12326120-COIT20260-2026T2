# Troubleshooting notes

Real issues hit while deploying the BookHaven stack in the AWS Academy Sandbox, kept here as evidence of the debugging process and so the next session does not repeat the same investigation.

## Issue 1: ALB returned 504 Gateway Timeout on first deploy

**Symptom.** After `CREATE_COMPLETE`, the Application Load Balancer URL returned `504 Gateway Timeout`. The target group showed both EC2 instances as `Unhealthy` with reason "Request timed out".

![Target group showing both EC2 instances Unhealthy with "Request timed out"](screenshots/fig13a-target-group-unhealthy-initial.png)

**Investigation.**
- Confirmed the instances had booted and passed EC2 status checks (2/2).
- Confirmed the instance IAM role was `LabRole` via the instance profile, so credentials were not the problem.

![EC2 instance security tab confirming LabRole attached via the instance profile](screenshots/fig16-instance-iam-role.png)

- Confirmed the private app subnet's route table had a `0.0.0.0/0` route to the NAT Gateway, so outbound internet access was in place.

![Private application subnet route table showing a route to the NAT Gateway](screenshots/fig05b-app-subnet-route-to-nat.png)

- Pulled the EC2 system log (Actions -> Monitor and troubleshoot -> Get system log) for one instance. The log showed the user data script running to completion in about 54 seconds: `dnf update`, package install, `git clone`, venv creation, `pip install`, and `systemctl enable --now bookhaven` all succeeded with no errors.

**Root cause.** The original `app.py` called `init_db()` at import time, before the Flask app object was handed to gunicorn. `init_db()` opened a database connection and, on any failure, raised an exception that killed the whole gunicorn worker before it ever bound to port 8080. Because nothing was listening on 8080, the ALB health check (`/health`) never got a response, and instances cycled between starting and being replaced by the Auto Scaling group.

**Fix.** Made database initialisation lazy:
- `/health` no longer touches the database at all, so a database problem never removes a healthy web server from the target group.
- A `before_request` hook initialises the schema on the first real request only, wrapped in a try/except.
- On failure, the app returns an HTTP 503 page that displays the actual exception message, instead of the worker dying silently.

This surfaced the real, underlying issue (below) instead of masking it as a generic timeout.

## Issue 2: 503 page reported a missing `cryptography` package

**Symptom.** Once the lazy-init fix above was deployed, the app started correctly and the ALB returned a proper response: an HTTP 503 page (not a timeout) naming the exact PyMySQL error.

![BookHaven 503 page showing the PyMySQL error: 'cryptography' package is required for sha256_password or caching_sha2_password auth methods](screenshots/fig-troubleshoot-cryptography-error.png)

**Root cause.** RDS for MySQL 8.0 defaults to the `caching_sha2_password` authentication plugin. PyMySQL supports this plugin, but only if the optional `cryptography` package is installed alongside it. The original `requirements.txt` listed `pymysql` but not `cryptography`, so the authentication handshake to RDS failed on every connection attempt.

**Fix.** Added `cryptography==43.0.3` to `requirements.txt`. Verified locally against a MySQL user forced onto `caching_sha2_password` before redeploying.

**Lesson for the report.** This is a common and easy-to-miss gotcha when connecting PyMySQL to MySQL 8+: the base `pymysql` package is enough for the older `mysql_native_password` plugin, but RDS's MySQL 8 default requires the extra dependency. Worth a line in the assessment justification under "high performing" / "functional design", since the deep health check (`/health/db`) and the lazy-init design are what allowed this to be diagnosed quickly rather than looking like an unexplained infrastructure failure.

## Confirmed working, and recovery evidence

After both fixes were pushed and the instances refreshed, the target group showed both instances healthy and the CloudWatch alarms recovered from the incident, visible in the `bookhaven-unhealthy-hosts` graph below.

![CloudWatch alarms for high CPU and unhealthy host count, both OK, with the unhealthy-host graph showing the spike and recovery from this incident](screenshots/fig22-cloudwatch-alarms.png)

## Timeline

| Step | Result |
| --- | --- |
| First deploy | Stack `CREATE_COMPLETE`, app unreachable (504) |
| Read EC2 system log | Boot script fine, app crash suspected |
| Made DB init lazy, added diagnostic 503 page | App reachable, real error now visible: missing `cryptography` |
| Added `cryptography` to `requirements.txt`, terminated instances to force refresh | App fully working, catalogue and orders functional, confirmed on two instances in two AZs |
