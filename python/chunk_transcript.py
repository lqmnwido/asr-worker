import argparse
import json
import io
import math
from minio import Minio
from transcript_storage import load_transcript
from transcript_acceptance import analysis_segments


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--transcript-key", required=True)
    parser.add_argument("--minio-url", required=True)
    parser.add_argument("--minio-access-key", required=True)
    parser.add_argument("--minio-secret-key", required=True)
    parser.add_argument("--minio-bucket", required=True)
    parser.add_argument("--chunk-size", type=int, default=25)
    args = parser.parse_args()

    client = Minio(
        args.minio_url.replace("http://", "").replace("https://", ""),
        access_key=args.minio_access_key,
        secret_key=args.minio_secret_key,
        secure=args.minio_url.startswith("https"),
    )

    data = load_transcript(client, args.minio_bucket, args.transcript_key)
    segments = analysis_segments(data.get("segments", []))

    if not segments:
        print(json.dumps([]))
        return

    chunk_keys = []
    num_chunks = math.ceil(len(segments) / args.chunk_size)

    for i in range(num_chunks):
        chunk_segments = segments[i * args.chunk_size:(i + 1) * args.chunk_size]
        chunk_index = i + 1
        chunk_key = f"results/{args.job_id}/chunk_transcript/chunk_{chunk_index}.json"

        chunk_data = {
            "jobId": args.job_id,
            "chunkIndex": chunk_index,
            "totalChunks": num_chunks,
            "segments": chunk_segments,
        }

        chunk_json = json.dumps(chunk_data, indent=2).encode("utf-8")
        client.put_object(
            args.minio_bucket, chunk_key,
            io.BytesIO(chunk_json), len(chunk_json),
            content_type="application/json",
        )
        chunk_keys.append(chunk_key)

    print(json.dumps(chunk_keys))


if __name__ == "__main__":
    main()
