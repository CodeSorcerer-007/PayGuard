"""Single cross-platform entry point: python -m payguard."""

from __future__ import annotations

import uvicorn

from payguard.config import load_settings


def main() -> None:
    cfg = load_settings()
    uvicorn.run(
        "payguard.api:app",
        host=cfg.host,
        port=cfg.port,
        workers=1,  # Single backend process owns the serial port!
        reload=False,
    )


if __name__ == "__main__":
    main()
