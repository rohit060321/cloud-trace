"""One uploaded envelope per investigation. Output is keyed by input digest."""

import json
import os
from urllib.parse import unquote_plus

from .run import LIMIT, investigate


def handle(event, s3, bucket, model):
    outputs = []
    for record in event["Records"]:
        obj = record["s3"]["object"]
        key = unquote_plus(obj["key"])
        if (
            record["s3"]["bucket"]["name"] != bucket
            or not key.startswith("input/")
            or not key.endswith(".json")
        ):
            continue
        data = s3.get_object(
            Bucket=bucket, Key=key, IfMatch='"' + obj["eTag"].strip('"') + '"'
        )["Body"].read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("Envelope too large")
        envelope = json.loads(data)
        case = json.dumps(envelope["case"], sort_keys=True).encode()
        if model:
            report = investigate(case, model=model)
        else:
            report = investigate(case, json.dumps(envelope["claims"]))
        from hashlib import sha256

        output = "reports/" + sha256(data + model.encode()).hexdigest() + ".json"
        report["input_key"] = key
        s3.put_object(
            Bucket=bucket,
            Key=output,
            Body=json.dumps(report, indent=2).encode(),
            ContentType="application/json",
        )
        outputs.append(output)
    return outputs


def handler(event, context):
    import boto3

    try:
        return handle(
            event,
            boto3.client("s3"),
            os.environ["BUCKET_NAME"],
            os.getenv("MODEL_ID", ""),
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError("Invalid CloudTrace input or model response") from None
