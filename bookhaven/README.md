# BookHaven catalogue app

Flask + MySQL proof-of-concept application for COIT20260 Assessment 2.
It is deliberately small so the focus of the assessment stays on the AWS architecture.

## What it does

- View, add, edit and delete book listings (title, author, genre, price, stock)
- View, place and cancel orders; placing an order decrements stock, cancelling returns it
- `/health` shallow health check for the Application Load Balancer target group
- `/health/db` deep check that also tests the RDS connection
- Every page footer shows the EC2 instance ID and Availability Zone that served the request

## Configuration

Credentials are never in the code. At startup the app reads these parameters from
AWS Systems Manager Parameter Store (the password is a SecureString):

| Parameter | Example |
| --- | --- |
| `/bookhaven/db/host` | `bookhaven-db.xxxx.us-east-1.rds.amazonaws.com` |
| `/bookhaven/db/name` | `bookhaven` |
| `/bookhaven/db/username` | `admin` |
| `/bookhaven/db/password` | SecureString |

For local testing, set `DB_HOST`, `DB_NAME`, `DB_USER` and `DB_PASSWORD` as
environment variables instead and Parameter Store is skipped.

## Running locally

```
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt
set DB_HOST=localhost
set DB_NAME=bookhaven
set DB_USER=root
set DB_PASSWORD=yourpassword
python app.py
```

Then open http://localhost:8080.

## Running on EC2

`userdata.sh` is the launch-template user data. It installs Python, clones this
repository, creates a virtual environment and starts the app under systemd with
gunicorn on port 8080. The ALB target group forwards to port 8080 and health
checks `/health`.
