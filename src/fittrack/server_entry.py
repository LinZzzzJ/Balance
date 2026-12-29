"""Container entry using only explicitly configured persistent storage."""

import os
import sys
from pathlib import Path


def main():
    root = Path(os.environ.get("FITTRACK_DATA_ROOT", "/data"))
    root.mkdir(parents=True, exist_ok=True)
    url = os.environ.get("FITTRACK_PUBLIC_URL", "")
    if not url:
        raise SystemExit("FITTRACK_PUBLIC_URL must be configured before server startup")
    args = [
        "fittrack",
        "--data-root",
        str(root),
        "--mode",
        "server",
        "--host",
        "0.0.0.0",
        "--port",
        "8788",
        "--no-browser",
        "--no-shortcuts",
        "--public-url",
        url,
        "--trusted-proxy",
        os.environ.get("FITTRACK_TRUSTED_PROXY", ""),
    ]
    args.extend(
        [
            "--account-storage-mib",
            os.environ.get("FITTRACK_ACCOUNT_STORAGE_MIB", "1024"),
            "--ai-daily-limit",
            os.environ.get("FITTRACK_AI_DAILY_LIMIT", "30"),
        ]
    )
    for value in os.environ.get("FITTRACK_AI_PROVIDERS", "https://api.deepseek.com").split(","):
        args.extend(["--allowed-provider", value.strip()])
    sys.argv = args
    from fittrack.cli import main as cli

    return cli()


if __name__ == "__main__":
    raise SystemExit(main())
