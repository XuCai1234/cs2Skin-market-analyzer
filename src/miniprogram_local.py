"""Run the local API and background collectors for mini program development."""

from __future__ import annotations

import os

from src import web_server


def main() -> None:
    # web_server loads .env during import. This entry point explicitly enables
    # collection for the current process without changing the user's .env.
    os.environ["ENABLE_PRICE_COLLECTOR"] = "true"
    os.environ["ENABLE_OPPORTUNITY_COLLECTOR"] = "true"
    os.environ["HOST"] = "127.0.0.1"
    web_server.main()


if __name__ == "__main__":
    main()
