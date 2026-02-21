import os
from pathlib import Path

import uvicorn


def main() -> None:
    # Load .env from codebase root if present
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if env_path.is_file():
        from dotenv import load_dotenv
        load_dotenv(env_path, override=False)

    from apps.api_gateway.app import create_api_app
    app = create_api_app()

    host = os.environ.get("API_HOST", "127.0.0.1")
    port = int(os.environ.get("API_PORT", "8010"))
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
