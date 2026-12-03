"""Start the Claude Computer web app."""

import logging

from aiohttp import web

from . import config
from .server import create_app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    logging.getLogger("httpcore2").setLevel(logging.WARNING)
    logging.info("Claude Computer %s starting on port %s", config.VERSION, config.PORT)
    web.run_app(create_app(), host="0.0.0.0", port=config.PORT, access_log=None, print=None)


if __name__ == "__main__":
    main()
