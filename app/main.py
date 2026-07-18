from flask import Flask
from app.database import init_db
from app.api.routes import api


def create_app():
    app = Flask(__name__)
    init_db()
    app.register_blueprint(api, url_prefix="/api/v1")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(debug=True, port=5000)
