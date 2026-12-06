from flask import (
    Blueprint,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    return render_template("index.html", name="world")


@main_bp.route("/items/<int:item_id>")
def item(item_id):
    return render_template("item.html", item_id=item_id)


@main_bp.route("/api/items", methods=["POST"])
def create_item():
    data = request.get_json()
    if not data:
        return jsonify(error="bad request"), 400
    return jsonify(id=1, name=data["name"]), 201


@main_bp.route("/login", methods=["POST"])
def login():
    name = request.form["name"]
    session["user"] = name
    flash("登录成功")
    return redirect(url_for("main.index"))


@main_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("main.index"))


@main_bp.before_request
def load_user():
    g.user = session.get("user")
