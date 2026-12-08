"""Start the local Telegram officer adapter from the repository checkout."""
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.channels.telegram import config, dispatch, run

__all__ = ["config", "dispatch", "run"]


if __name__ == "__main__":
    asyncio.run(run())
