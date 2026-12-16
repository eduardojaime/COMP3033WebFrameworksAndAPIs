"""Compare PostgreSQL connections with TLS required and optionally disabled."""

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError


load_dotenv(Path(__file__).with_name(".env"))


def test_connection(database_url: str, sslmode: str) -> bool:
    """Run a read-only query and report whether the connection used TLS."""
    url = make_url(database_url).update_query_dict({"sslmode": sslmode})
    engine = create_engine(
        url,
        connect_args={"connect_timeout": 10},
        hide_parameters=True,
    )

    try:
        with engine.connect() as connection:
            ssl_in_use = connection.execute(
                text(
                    "SELECT ssl FROM pg_stat_ssl "
                    "WHERE pid = pg_backend_pid()"
                )
            ).scalar_one()
        print(f"sslmode={sslmode}: connected; server reports ssl={ssl_in_use}")
        return True
    except SQLAlchemyError as error:
        print(f"sslmode={sslmode}: failed ({type(error).__name__}): {error}")
        return False
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--include-insecure",
        action="store_true",
        help="also attempt one connection without TLS (diagnostic only)",
    )
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        parser.error(
            "DATABASE_URL is not set; add it to this folder's .env "
            "or the process environment"
        )

    results = [test_connection(database_url, "require")]

    if args.include_insecure:
        print(
            "Warning: the next connection will not encrypt database "
            "traffic in transit."
        )
        try:
            confirmation = input("Type DISABLE SSL to continue: ")
        except EOFError:
            confirmation = ""

        if confirmation == "DISABLE SSL":
            results.append(test_connection(database_url, "disable"))
        else:
            print("Unencrypted test skipped.")

    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
