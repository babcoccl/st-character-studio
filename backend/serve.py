import os

import uvicorn
from dotenv import load_dotenv

if __name__ == "__main__":
    load_dotenv(".env")
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=os.getenv("STUDIO_HOST", "127.0.0.1"),
        port=int(os.getenv("STUDIO_PORT", "8787")),
        timeout_graceful_shutdown=2,
    )
