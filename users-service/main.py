
import os
import json
import logging

from flask import Flask, request, jsonify
from prometheus_flask_exporter import PrometheusMetrics
import psycopg2
import redis

from psycopg2.extras import RealDictCursor
from psycopg2.errors import UniqueViolation

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)

# Metriques Prometheus
metrics = PrometheusMetrics(app)

# Connexion Redis
cache = redis.Redis(
    host=os.getenv("REDIS_HOST", "localhost"),
    port=int(os.getenv("REDIS_PORT", "6379")),
    decode_responses=True
)

CACHE_KEY = "users:all"
CACHE_TTL = 60


# Connexion PostgreSQL
def get_db_connection():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        database=os.getenv("DB_NAME", "cloud_users"),
        user=os.getenv("DB_USER", "cloud_admin"),
        password=os.getenv("DB_PASSWORD", "CloudPassword2026!"),
        port=os.getenv("DB_PORT", "5432")
    )


# Invalidation du cache
def invalidate_users_cache():
    try:
        cache.delete(CACHE_KEY)
        app.logger.info("Cache utilisateurs invalide")
    except redis.RedisError as error:
        app.logger.warning("Erreur Redis lors de l'invalidation : %s", error)


# Vérification du service
@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "Users service is running"
    }), 200


# Ajouter un utilisateur
@app.route("/users", methods=["POST"])
def create_user():
    data = request.get_json(silent=True)

    if not data or not data.get("name") or not data.get("email"):
        return jsonify({
            "error": "Name and email are required"
        }), 400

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

        invalidate_users_cache()

        return jsonify({
            "id": user[0],
            "name": user[1],
            "email": user[2],
            "created_at": user[3].isoformat()
        }), 201

    except UniqueViolation:
        conn.rollback()
        return jsonify({
            "error": "This email already exists"
        }), 409

    finally:
        conn.close()


# Afficher tous les utilisateurs SANS Redis
@app.route("/users/no-cache", methods=["GET"])
def get_users_no_cache():
    conn = get_db_connection()

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT id, name, email, created_at
                FROM users
                ORDER BY id
                """
            )
            users = cursor.fetchall()

        for user in users:
            user["created_at"] = user["created_at"].isoformat()

        response = jsonify(users)
        response.headers["X-Cache"] = "NO-CACHE"

        return response, 200

    finally:
        conn.close()


# Afficher tous les utilisateurs AVEC Redis
@app.route("/users", methods=["GET"])
def get_users():

    # 1. Chercher les utilisateurs dans Redis
    try:
        cached_users = cache.get(CACHE_KEY)

        if cached_users is not None:
            app.logger.info("CACHE HIT : données récupérées depuis Redis")

            response = jsonify(json.loads(cached_users))
            response.headers["X-Cache"] = "HIT"
            return response, 200

    except redis.RedisError as error:
        app.logger.warning("Redis indisponible : %s", error)

    # 2. Si le cache est absent, interroger PostgreSQL
    app.logger.info("CACHE MISS : lecture depuis PostgreSQL")

    conn = get_db_connection()

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT id, name, email, created_at
                FROM users
                ORDER BY id
                """
            )
            users = cursor.fetchall()

        for user in users:
            user["created_at"] = user["created_at"].isoformat()

        # 3. Enregistrer les résultats dans Redis pendant 60 secondes
        try:
            cache.setex(
                CACHE_KEY,
                CACHE_TTL,
                json.dumps(users)
            )
            app.logger.info("Données enregistrées dans Redis pour 60 secondes")

        except redis.RedisError as error:
            app.logger.warning("Impossible d'enregistrer le cache : %s", error)

        response = jsonify(users)
        response.headers["X-Cache"] = "MISS"
        return response, 200

    finally:
        conn.close()


# Afficher un utilisateur par son identifiant
@app.route("/users/<int:user_id>", methods=["GET"])
def get_user(user_id):
    conn = get_db_connection()

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT id, name, email, created_at
                FROM users
                WHERE id = %s
                """,
                (user_id,)
            )
            user = cursor.fetchone()

        if user is None:
            return jsonify({
                "error": "User not found"
            }), 404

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
                """
                DELETE FROM users
                WHERE id = %s
                RETURNING id
                """,
                (user_id,)
            )

            deleted_user = cursor.fetchone()
            conn.commit()

        if deleted_user is None:
            return jsonify({
                "error": "User not found"
            }), 404

        invalidate_users_cache()

        return "", 204

    finally:
        conn.close()


# Démarrage du serveur
if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
