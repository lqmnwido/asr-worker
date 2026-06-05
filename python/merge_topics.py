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
    topic_key = f"results/{args.job_id}/topic.json"

    # 1. List and sort all per-chunk topic files
    chunk_files = []
    try:
        objects = client.list_objects(args.minio_bucket, prefix=prefix, recursive=True)
        for obj in objects:
            match = re.search(r"topics_chunk_(\d+)\.json$", obj.object_name)
            if match:
                chunk_files.append((int(match.group(1)), obj.object_name))
    except S3Error:
        pass

    if not chunk_files:
        # No chunk files found — output empty topic
        empty = {"jobId": args.job_id, "topics": [], "model": "chunk-merged"}
        data = json.dumps(empty, indent=2, ensure_ascii=False).encode("utf-8")
        client.put_object(args.minio_bucket, topic_key, io.BytesIO(data), len(data), content_type="application/json")
        print(topic_key)
        return

    chunk_files.sort(key=lambda x: x[0])

    # 2. Merge all topics in order
    all_topics = []
    seen_titles = set()
    for _, obj_name in chunk_files:
        response = client.get_object(args.minio_bucket, obj_name)
        chunk_data = json.loads(response.read().decode("utf-8"))
        for t in chunk_data.get("topics", []):
            title = t.get("titleMalay", "")
            # Deduplicate by title
            if title and title not in seen_titles:
                seen_titles.add(title)
                all_topics.append(t)
            elif not title:
                all_topics.append(t)

    # 3. Save merged topic.json
    merged = {
        "jobId": args.job_id,
        "topics": all_topics,
        "model": "chunk-merged",
    }
    data = json.dumps(merged, indent=2, ensure_ascii=False).encode("utf-8")
    client.put_object(args.minio_bucket, topic_key, io.BytesIO(data), len(data), content_type="application/json")
    print(topic_key)


if __name__ == "__main__":
    main()
