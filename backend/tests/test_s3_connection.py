
import boto3
import os
from dotenv import load_dotenv

load_dotenv()

s3 = boto3.client(
    "s3",
    region_name=os.getenv("AWS_REGION")
)

try:
    s3.head_bucket(
        Bucket=os.getenv("AWS_S3_BUCKET")
    )
    print("SUCCESS: Connected to AWS S3!")

except Exception as e:
    print("S3 connection failed:", e)
