"""AWS Lambda ASGI entrypoint powered by Mangum."""

from mangum import Mangum

from src.api.app import app

lambda_handler = Mangum(app, lifespan="off")
