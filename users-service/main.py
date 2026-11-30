import os
from flask import Flask, request, jsonify
from prometheus_flask_exporter import PrometheusMetrics
import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.errors import UniqueViolation

app = Flask(__name__)

# Activation des metriques Prometheus
metrics = PrometheusMetrics(app)

# Connexion a PostgreSQL
def get_db_connection():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        database=os.getenv("DB_NAME", "cloud_users"),
        user=os.getenv("DB_USER", "cloud_admin"),
        password=os.getenv("DB_PASSWORD", "CloudPassword2026!"),
        port=os.getenv("DB_PORT", "5432")
    )

# Route de verification
@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "Users service is running"}), 200

# Ajouter un utilisateur
@app.route("/users", methods=["POST"])
def create_user():
    data = request.get_json(silent=True)

    if not data or not data.get("name") or not data.get("email"):
        return jsonify({"error": "Name and email are required"}), 400

    conn = get_db_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO users (name, email)
                VALUES (%s, %s)
                RETURNING id, name, email, created_at
                """,
                (data["name"], data["email"])
            )
            user = cursor.fetchone()
            conn.commit()

        return jsonify({
            "id": user[0],
            "name": user[1],
            "email": user[2],
            "created_at": user[3].isoformat()
        }), 201

    except UniqueViolation:
        conn.rollback()
        return jsonify({"error": "This email already exists"}), 409

    finally:
        conn.close()

# Afficher tous les utilisateurs
@app.route("/users", methods=["GET"])
def get_users():
    conn = get_db_connection()

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                "SELECT id, name, email, created_at FROM users ORDER BY id"
            )
            users = cursor.fetchall()

        for user in users:
            user["created_at"] = user["created_at"].isoformat()

        return jsonify(users), 200

    finally:
        conn.close()

# Afficher un utilisateur par son identifiant
@app.route("/users/<int:user_id>", methods=["GET"])
def get_user(user_id):
    conn = get_db_connection()

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                "SELECT id, name, email, created_at FROM users WHERE id = %s",
                (user_id,)
            )
            user = cursor.fetchone()

        if user is None:
            return jsonify({"error": "User not found"}), 404

        user["created_at"] = user["created_at"].isoformat()
        return jsonify(user), 200

    finally:
        conn.close()

# Supprimer un utilisateur
@app.route("/users/<int:user_id>", methods=["DELETE"])
def delete_user(user_id):
    conn = get_db_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "DELETE FROM users WHERE id = %s RETURNING id",
                (user_id,)
            )
            deleted_user = cursor.fetchone()
            conn.commit()

        if deleted_user is None:
            return jsonify({"error": "User not found"}), 404

        return "", 204

    finally:
        conn.close()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
