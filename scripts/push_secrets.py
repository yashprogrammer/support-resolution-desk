# /// script
# requires-python = ">=3.11"
# dependencies = ["boto3"]
# ///
"""Copy the keys in .env to AWS Parameter Store, encrypted. You run this yourself:

    uv run scripts/push_secrets.py

It prints parameter names only, never values. Run it again after changing a key.
"""
import pathlib
import sys

import boto3

ENV = pathlib.Path(__file__).resolve().parents[1] / ".env"
NAMES = ["STRIPE_SECRET_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL"]


def main() -> None:
    values = {}
    for line in ENV.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("\"'")

    missing = [n for n in NAMES if not values.get(n)]
    if missing:
        sys.exit(f"Still empty in .env: {', '.join(missing)}")
    if not values["STRIPE_SECRET_KEY"].startswith(("sk_test_", "rk_test_")):
        sys.exit("STRIPE_SECRET_KEY is not a test key. Nothing was sent.")

    ssm = boto3.client("ssm", region_name="us-east-1")
    for name in NAMES:
        path = f"/support-desk/{name.lower()}"
        ssm.put_parameter(Name=path, Value=values[name], Type="SecureString", Overwrite=True)
        print("saved", path)


if __name__ == "__main__":
    main()
