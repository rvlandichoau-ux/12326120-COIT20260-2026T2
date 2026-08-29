"""
BookHaven catalogue web application.

A small Flask app that lets staff and customers view, add, edit and delete
book listings and order records. Database credentials are never stored in
this code: they are read at startup from AWS Systems Manager Parameter Store
(SecureString for the password), or from environment variables when running
outside AWS.

Every page shows the EC2 instance ID and Availability Zone that served it,
so load balancing and failover can be demonstrated visually.
"""

import os
import time
import logging
from functools import lru_cache

import pymysql
import requests
from flask import Flask, render_template, request, redirect, url_for, flash, abort

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bookhaven")

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "bookhaven-poc")

SSM_PREFIX = os.environ.get("SSM_PREFIX", "/bookhaven/db")
AWS_REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")


# ---------------------------------------------------------------------------
# Configuration: environment variables first, then SSM Parameter Store
# ---------------------------------------------------------------------------

def load_db_config():
    """Return a dict with host, name, user, password.

    Environment variables win (useful for local testing). Otherwise the values
    are fetched from SSM Parameter Store using the EC2 instance role
    (LabInstanceProfile in the Academy sandbox), so no credentials live in
    the code or on disk.
    """
    if os.environ.get("DB_HOST"):
        return {
            "host": os.environ["DB_HOST"],
            "name": os.environ.get("DB_NAME", "bookhaven"),
            "user": os.environ.get("DB_USER", "admin"),
            "password": os.environ.get("DB_PASSWORD", ""),
        }

    import boto3  # imported lazily so local runs do not need it

    ssm = boto3.client("ssm", region_name=AWS_REGION)
    names = [f"{SSM_PREFIX}/{k}" for k in ("host", "name", "username", "password")]
    last_err = None
    for attempt in range(3):
        try:
            resp = ssm.get_parameters(Names=names, WithDecryption=True)
            values = {p["Name"].rsplit("/", 1)[-1]: p["Value"] for p in resp["Parameters"]}
            missing = [n for n in names if n.rsplit("/", 1)[-1] not in values]
            if missing:
                raise RuntimeError(f"Missing SSM parameters: {missing}")
            log.info("Loaded DB configuration from SSM Parameter Store")
            return {
                "host": values["host"],
                "name": values["name"],
                "user": values["username"],
                "password": values["password"],
            }
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            log.warning("SSM fetch attempt %d failed: %s", attempt + 1, exc)
            time.sleep(2)
    raise RuntimeError(f"Could not load DB configuration from SSM: {last_err}")


DB = None


def get_conn():
    """Open a new autocommit connection for this request."""
    global DB
    if DB is None:
        DB = load_db_config()
    return pymysql.connect(
        host=DB["host"],
        user=DB["user"],
        password=DB["password"],
        database=DB["name"],
        autocommit=True,
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5,
    )


def init_db():
    """Create tables and seed sample data. Safe to run on every instance."""
    conn = get_conn()

    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS books (
                id INT AUTO_INCREMENT PRIMARY KEY,
                title VARCHAR(200) NOT NULL,
                author VARCHAR(120) NOT NULL,
                genre VARCHAR(60) NOT NULL,
                price DECIMAL(8,2) NOT NULL,
                stock INT NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INT AUTO_INCREMENT PRIMARY KEY,
                book_id INT NOT NULL,
                customer VARCHAR(120) NOT NULL,
                quantity INT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT fk_orders_book FOREIGN KEY (book_id)
                    REFERENCES books(id) ON DELETE CASCADE
            )
            """
        )
        cur.execute("SELECT COUNT(*) AS n FROM books")
        if cur.fetchone()["n"] == 0:
            cur.executemany(
                "INSERT INTO books (title, author, genre, price, stock) VALUES (%s, %s, %s, %s, %s)",
                [
                    ("The Silent Orchard", "M. Renwick", "Fiction", 24.99, 18),
                    ("Harbour Lights", "E. Calloway", "Fiction", 19.50, 7),
                    ("A Field Guide to Clouds", "R. Ashdown", "Science", 32.00, 12),
                    ("The Last Cartographer", "S. Okafor", "History", 27.95, 4),
                    ("Second Hand Stars", "J. Whitlam", "Poetry", 14.99, 21),
                ],
            )
            log.info("Seeded sample books")
    conn.close()


# ---------------------------------------------------------------------------
# Instance metadata (IMDSv2) for the footer, used to prove load balancing
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def instance_info():
    base = "http://169.254.169.254/latest"
    try:
        token = requests.put(
            f"{base}/api/token",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "21600"},
            timeout=1,
        ).text
        hdr = {"X-aws-ec2-metadata-token": token}
        iid = requests.get(f"{base}/meta-data/instance-id", headers=hdr, timeout=1).text
        az = requests.get(f"{base}/meta-data/placement/availability-zone", headers=hdr, timeout=1).text
        return {"instance_id": iid, "az": az}
    except Exception:  # noqa: BLE001
        return {"instance_id": "local", "az": "n/a"}


@app.context_processor
def inject_instance():
    return {"instance": instance_info()}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/health")
def health():
    """Shallow check used by the ALB target group. Returns 200 if the app is up."""
    return {"status": "ok", **instance_info()}, 200


@app.route("/health/db")
def health_db():
    """Deep check that also verifies the database connection."""
    try:
        conn = get_conn()
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
        conn.close()
        return {"status": "ok", "database": "reachable", **instance_info()}, 200
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "database": str(exc)}, 503


@app.route("/")
def home():
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n, COALESCE(SUM(stock),0) AS units FROM books")
        stats = cur.fetchone()
        cur.execute("SELECT COUNT(*) AS n FROM orders")
        stats["orders"] = cur.fetchone()["n"]
    conn.close()
    return render_template("home.html", stats=stats)


@app.route("/catalogue")
def catalogue():
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM books ORDER BY title")
        books = cur.fetchall()
    conn.close()
    return render_template("catalogue.html", books=books)


def _book_from_form():
    try:
        return {
            "title": request.form["title"].strip(),
            "author": request.form["author"].strip(),
            "genre": request.form["genre"].strip(),
            "price": float(request.form["price"]),
            "stock": int(request.form["stock"]),
        }
    except (KeyError, ValueError):
        return None


@app.route("/books/new", methods=["GET", "POST"])
def book_new():
    if request.method == "POST":
        data = _book_from_form()
        if not data or not data["title"]:
            flash("Please fill in every field. Price and stock must be numbers.", "error")
            return render_template("book_form.html", book=request.form, mode="new")
        conn = get_conn()
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO books (title, author, genre, price, stock) VALUES (%s, %s, %s, %s, %s)",
                (data["title"], data["author"], data["genre"], data["price"], data["stock"]),
            )
        conn.close()
        flash(f"Added \"{data['title']}\" to the catalogue.", "ok")
        return redirect(url_for("catalogue"))
    return render_template("book_form.html", book={}, mode="new")


@app.route("/books/<int:book_id>/edit", methods=["GET", "POST"])
def book_edit(book_id):
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM books WHERE id = %s", (book_id,))
        book = cur.fetchone()
    if not book:
        conn.close()
        abort(404)
    if request.method == "POST":
        data = _book_from_form()
        if not data or not data["title"]:
            conn.close()
            flash("Please fill in every field. Price and stock must be numbers.", "error")
            return render_template("book_form.html", book=request.form, mode="edit", book_id=book_id)
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE books SET title=%s, author=%s, genre=%s, price=%s, stock=%s WHERE id=%s",
                (data["title"], data["author"], data["genre"], data["price"], data["stock"], book_id),
            )
        conn.close()
        flash(f"Saved changes to \"{data['title']}\".", "ok")
        return redirect(url_for("catalogue"))
    conn.close()
    return render_template("book_form.html", book=book, mode="edit", book_id=book_id)


@app.route("/books/<int:book_id>/delete", methods=["POST"])
def book_delete(book_id):
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT title FROM books WHERE id = %s", (book_id,))
        row = cur.fetchone()
        cur.execute("DELETE FROM books WHERE id = %s", (book_id,))
    conn.close()
    if row:
        flash(f"Deleted \"{row['title']}\".", "ok")
    return redirect(url_for("catalogue"))


@app.route("/orders")
def orders():
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT o.id, o.customer, o.quantity, o.created_at,
                   b.title, b.author, b.price, (o.quantity * b.price) AS total
            FROM orders o JOIN books b ON b.id = o.book_id
            ORDER BY o.created_at DESC
            """
        )
        rows = cur.fetchall()
    conn.close()
    return render_template("orders.html", orders=rows)


@app.route("/orders/new", methods=["GET", "POST"])
def order_new():
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT id, title, author, price, stock FROM books ORDER BY title")
        books = cur.fetchall()
    if request.method == "POST":
        try:
            book_id = int(request.form["book_id"])
            qty = int(request.form["quantity"])
            customer = request.form["customer"].strip()
        except (KeyError, ValueError):
            book_id, qty, customer = None, 0, ""
        book = next((b for b in books if b["id"] == book_id), None)
        if not book or qty < 1 or not customer:
            conn.close()
            flash("Choose a book, enter a customer name and a quantity of at least 1.", "error")
            return render_template("order_form.html", books=books, form=request.form)
        if qty > book["stock"]:
            conn.close()
            unit = "copy is" if book["stock"] == 1 else "copies are"
            flash(f"Only {book['stock']} {unit} in stock for \"{book['title']}\".", "error")
            return render_template("order_form.html", books=books, form=request.form)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO orders (book_id, customer, quantity) VALUES (%s, %s, %s)",
                (book_id, customer, qty),
            )
            cur.execute("UPDATE books SET stock = stock - %s WHERE id = %s", (qty, book_id))
        conn.close()
        flash(f"Order placed for {qty} x \"{book['title']}\". Stock updated.", "ok")
        return redirect(url_for("orders"))
    conn.close()
    return render_template("order_form.html", books=books, form={})


@app.route("/orders/<int:order_id>/delete", methods=["POST"])
def order_delete(order_id):
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT book_id, quantity FROM orders WHERE id = %s", (order_id,))
        row = cur.fetchone()
        if row:
            cur.execute("UPDATE books SET stock = stock + %s WHERE id = %s", (row["quantity"], row["book_id"]))
            cur.execute("DELETE FROM orders WHERE id = %s", (order_id,))
    conn.close()
    flash("Order cancelled and stock returned.", "ok")
    return redirect(url_for("orders"))


@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="That page does not exist."), 404


@app.errorhandler(500)
def server_error(_):
    return render_template("error.html", code=500, message="Something went wrong on the server."), 500


# ---------------------------------------------------------------------------
# Lazy database initialisation. /health never depends on the database, so a
# database problem never takes a web server out of the load balancer; instead
# the page reports what went wrong.
# ---------------------------------------------------------------------------

_db_ready = False


@app.before_request
def ensure_database():
    global _db_ready
    if _db_ready or request.path.startswith(("/health", "/static")):
        return None
    try:
        init_db()
        _db_ready = True
        return None
    except Exception as exc:  # noqa: BLE001
        log.error("Database initialisation failed: %s", exc)
        return render_template(
            "error.html",
            code=503,
            message="The catalogue database is not available yet.",
            detail=str(exc),
        ), 503

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)), debug=False)
