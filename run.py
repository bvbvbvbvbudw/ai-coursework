"""Single-command entry point for the SEO & Marketing Multi-Agent Analyzer."""

from __future__ import annotations

import uvicorn

from app.config import settings


def main() -> None:
    """Print startup banner and launch the Uvicorn ASGI server."""
    url = f"http://{settings.host}:{settings.port}"
    print("=" * 64)
    print("  Агент для SEO та маркетингового аналізу веб-ресурсів")
    print(f"  Відкрийте у браузері: {url}")
    print("=" * 64)
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
