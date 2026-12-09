import sys

import uvicorn

from app.config import get_settings


def main(argv: list[str] | None = None) -> None:
    """Start the backend. Auto-reload on code changes only with `--reload` (developers): a
    reload would restart the backend in the middle of a mission, and an installed app never
    reloads."""
    argv = sys.argv[1:] if argv is None else argv
    settings = get_settings()
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        reload="--reload" in argv,
    )


if __name__ == "__main__":
    main()
