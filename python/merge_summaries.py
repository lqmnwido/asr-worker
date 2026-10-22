import argparse
import json
import io
import re
from minio import Minio
from minio.error import S3Error


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--minio-url", required=True)
    parser.add_argument("--minio-access-key", required=True)
    parser.add_argument("--minio-secret-key", required=True)
    parser.add_argument("--minio-bucket", required=True)
    args = parser.parse_args()

    client = Minio(
        args.minio_url.replace("http://", "").replace("https://", ""),
        access_key=args.minio_access_key,
        secret_key=args.minio_secret_key,
        secure=args.minio_url.startswith("https"),
    )

    prefix = f"results/{args.job_id}/chunks/"
    summary_key = f"results/{args.job_id}/summarize.json"

    # 1. List and sort all per-chunk summary files
    chunk_files = []
    try:
        objects = client.list_objects(args.minio_bucket, prefix=prefix, recursive=True)
        for obj in objects:
            match = re.search(r"summary_chunk_(\d+)\.json$", obj.object_name)
            if match:
                chunk_files.append((int(match.group(1)), obj.object_name))
    except S3Error:
        pass

    if not chunk_files:
        empty = {"jobId": args.job_id, "summaryMalay": "Tiada transkripsi tersedia.", "summaryEnglish": "Pending translation...", "model": "chunk-merged"}
        data = json.dumps(empty, indent=2, ensure_ascii=False).encode("utf-8")
        client.put_object(args.minio_bucket, summary_key, io.BytesIO(data), len(data), content_type="application/json")
        print(summary_key)
        return

    chunk_files.sort(key=lambda x: x[0])

    # 2. Merge: concatenate summaries from each chunk
    summaries = []
    claims = []
    rejected_claims = 0
    for _, obj_name in chunk_files:
        response = client.get_object(args.minio_bucket, obj_name)
        chunk_data = json.loads(response.read().decode("utf-8"))
        claims.extend(chunk_data.get("claims", []))
        rejected_claims += chunk_data.get("rejectedClaimCount", 0)
        sm = chunk_data.get("summaryMalay", "")
        if sm and "Error" not in sm:
            summaries.append(sm)

    combined = "\n\n".join(summaries) if summaries else "Tiada transkripsi tersedia."

    merged = {
        "jobId": args.job_id,
        "summaryMalay": combined,
        "summaryEnglish": "Pending translation...",
        "model": "chunk-merged",
        "status": "draft_needs_audio_review",
        "claims": claims,
        "rejectedClaimCount": rejected_claims,
        "sourceAudioKey": f"normalized/{args.job_id}/audio.wav",
    }
    data = json.dumps(merged, indent=2, ensure_ascii=False).encode("utf-8")
    client.put_object(args.minio_bucket, summary_key, io.BytesIO(data), len(data), content_type="application/json")
    print(summary_key)


if __name__ == "__main__":
    main()
