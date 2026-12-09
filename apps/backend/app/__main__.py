import sys

import uvicorn

from app.config import get_settings


def check() -> int:
    """Self-test for the installer build (`python -m app --check`): prints ok, or why not."""
    from app.check import run_check

    try:
        run_check()
    except Exception as exc:  # report any failure as text and a non-zero exit code
        print(f"check failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print("ok")
    return 0


def main(argv: list[str] | None = None) -> None:
    """Start the backend. Auto-reload on code changes only with `--reload` (developers): a
    reload would restart the backend in the middle of a mission, and an installed app never
    reloads. `--check` runs the self-test of a bundled backend and exits (PRD D93)."""
    argv = sys.argv[1:] if argv is None else argv
    if "--check" in argv:
        raise SystemExit(check())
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
