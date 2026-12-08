
import os

from dotenv import load_dotenv

load_dotenv()


def get_database_url() -> str:
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise RuntimeError(
            "DATABASE_URL is missing. Configure it in your .env file."
        )

    if not database_url.startswith("postgresql+psycopg://"):
        raise ValueError(
            "DATABASE_URL must use postgresql+psycopg://"
        )

    return database_url
