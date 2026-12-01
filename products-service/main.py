import os
from flask import Flask, request, jsonify
from prometheus_flask_exporter import PrometheusMetrics
import psycopg2
from psycopg2.extras import RealDictCursor

app = Flask(__name__)
metrics = PrometheusMetrics(app)

def get_db_connection():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "postgres"),
        database=os.getenv("DB_NAME", "cloud_users"),
        user=os.getenv("DB_USER", "cloud_admin"),
        password=os.getenv("DB_PASSWORD"),
        port=os.getenv("DB_PORT", "5432")
    )

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "Products service is running"}), 200

@app.route("/products", methods=["POST"])
def create_product():
    data = request.get_json(silent=True)

    if not data or not isinstance(data.get("name"), str) or not data["name"].strip():
        return jsonify({"error": "Product name is required"}), 400

    try:
        price = float(data.get("price"))
        stock = int(data.get("stock", 0))
        if price <= 0 or stock < 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid price or stock"}), 400

    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("""
                INSERT INTO products (name, description, price, stock)
                VALUES (%s, %s, %s, %s)
                RETURNING id, name, description, price, stock, created_at
            """, (data["name"].strip(), data.get("description", ""), price, stock))
            product = cursor.fetchone()
            conn.commit()

        product["price"] = float(product["price"])
        product["created_at"] = product["created_at"].isoformat()
        return jsonify(product), 201
    finally:
        conn.close()

@app.route("/products", methods=["GET"])
def get_products():
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("SELECT * FROM products ORDER BY id")
            products = cursor.fetchall()

        for product in products:
            product["price"] = float(product["price"])
            product["created_at"] = product["created_at"].isoformat()

        return jsonify(products), 200
    finally:
        conn.close()

@app.route("/products/<int:product_id>", methods=["GET"])
def get_product(product_id):
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("SELECT * FROM products WHERE id = %s", (product_id,))
            product = cursor.fetchone()

        if product is None:
            return jsonify({"error": "Product not found"}), 404

        product["price"] = float(product["price"])
        product["created_at"] = product["created_at"].isoformat()
        return jsonify(product), 200
    finally:
        conn.close()

@app.route("/products/<int:product_id>", methods=["DELETE"])
def delete_product(product_id):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "DELETE FROM products WHERE id = %s RETURNING id",
                (product_id,)
            )
            deleted = cursor.fetchone()
            conn.commit()

        if deleted is None:
            return jsonify({"error": "Product not found"}), 404

        return "", 204
    finally:
        conn.close()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
