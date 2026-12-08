from flask import Flask
from flask_cors import CORS
from flask_smorest import Api

from app.config import Config
from app.errors.handlers import register_error_handlers
from app.routes.account import account_bp
from app.routes.auth import auth_bp
from app.routes.discovery import discovery_bp
from app.routes.health import health_bp
from app.routes.recommendation import recommendation_bp
from app.routes.spotify import spotify_bp
from app.routes.taste import taste_bp
from app.routes.user import user_bp
from app.routes.discovery import discovery_bp
from app.routes.swipe import swipe_bp
from app.routes.vault import vault_bp


def create_app():
    app = Flask(__name__)

    app.config.from_object(Config)

    CORS(
        app,
        resources={r"/api/*": {"origins": app.config["FRONTEND_URL"]}},
    )

    api = Api(app)

    api.register_blueprint(
        account_bp,
        url_prefix="/api/v1",
    )

    api.register_blueprint(
        health_bp,
        url_prefix="/api/v1",
    )

    api.register_blueprint(
        user_bp,
        url_prefix="/api/v1",
    )

    api.register_blueprint(
        spotify_bp,
        url_prefix="/api/v1",
    )

    api.register_blueprint(
        recommendation_bp,
        url_prefix="/api/v1",
    )

    api.register_blueprint(
        discovery_bp,
        url_prefix="/api/v1",
    )
    api.register_blueprint(
        taste_bp,
        url_prefix="/api/v1",
    )

    api.register_blueprint(
        swipe_bp,
        url_prefix="/api/v1",
    )

    api.register_blueprint(
        vault_bp,
        url_prefix="/api/v1",
    )

    app.register_blueprint(
        auth_bp,
        url_prefix="/api/auth/spotify",
    )

    register_error_handlers(app)

    return app
