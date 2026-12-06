from flask import Blueprint, abort, jsonify, request

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/stats")
def stats():
    return jsonify(users=10)


@admin_bp.route("/reset", methods=["POST"])
def reset():
    if request.headers.get("X-Token") != "secret":
        abort(403)
    return jsonify(ok=True)
