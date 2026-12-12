import os
import boto3
from dotenv import load_dotenv


def main() -> None:
    load_dotenv()

    bucket = os.getenv("AWS_S3_BUCKET")
    region = os.getenv("AWS_REGION")

    if not bucket or not region:
        print("ERROR: AWS_S3_BUCKET or AWS_REGION is missing from .env")
        raise SystemExit(1)

    s3 = boto3.client("s3", region_name=region)

    try:
        s3.head_bucket(Bucket=bucket)
        print("SUCCESS: Connected to AWS S3!")
        print("Bucket:", bucket)

    except Exception as e:
        print("S3 connection failed:", e)


if __name__ == "__main__":
    main()
