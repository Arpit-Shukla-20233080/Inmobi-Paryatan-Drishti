import logging

import uvicorn

from app.core.config import Settings

if __name__ == "__main__":
    settings = Settings()
    logging.basicConfig(level=settings.log_level, format="%(levelname)s %(name)s %(message)s")
    uvicorn.run(
        "app.main:app",
        host=settings.backend_host,
        port=settings.backend_port,
        workers=settings.backend_workers,
        log_level=settings.log_level.lower(),
        access_log=False,
        proxy_headers=False,
    )
