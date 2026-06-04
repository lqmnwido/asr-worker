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
    thematic_key = f"results/{args.job_id}/thematic.json"

    # 1. List and sort all per-chunk thematic files
    chunk_files = []
    try:
        objects = client.list_objects(args.minio_bucket, prefix=prefix, recursive=True)
        for obj in objects:
            match = re.search(r"themes_chunk_(\d+)\.json$", obj.object_name)
            if match:
                chunk_files.append((int(match.group(1)), obj.object_name))
    except S3Error:
        pass

    if not chunk_files:
        empty = {"jobId": args.job_id, "themes": [], "model": "chunk-merged"}
        data = json.dumps(empty, indent=2, ensure_ascii=False).encode("utf-8")
        client.put_object(args.minio_bucket, thematic_key, io.BytesIO(data), len(data), content_type="application/json")
        print(thematic_key)
        return

    chunk_files.sort(key=lambda x: x[0])

    # 2. Merge all themes in order, deduplicate by theme title
    all_themes = []
    seen_themes = set()
    for _, obj_name in chunk_files:
        response = client.get_object(args.minio_bucket, obj_name)
        chunk_data = json.loads(response.read().decode("utf-8"))
        for t in chunk_data.get("themes", []):
            title = t.get("themeMalay", "")
            if title and title not in seen_themes:
                seen_themes.add(title)
                all_themes.append(t)
            elif not title:
                all_themes.append(t)

    merged = {
        "jobId": args.job_id,
        "themes": all_themes,
        "model": "chunk-merged",
    }
    data = json.dumps(merged, indent=2, ensure_ascii=False).encode("utf-8")
    client.put_object(args.minio_bucket, thematic_key, io.BytesIO(data), len(data), content_type="application/json")
    print(thematic_key)


if __name__ == "__main__":
    main()
