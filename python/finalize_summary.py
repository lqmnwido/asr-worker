import argparse
import json
import io
import requests
from minio import Minio


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--minio-url", required=True)
    parser.add_argument("--minio-access-key", required=True)
    parser.add_argument("--minio-secret-key", required=True)
    parser.add_argument("--minio-bucket", required=True)
    parser.add_argument("--ollama-host", required=True)
    parser.add_argument("--ollama-model", required=True)
    args = parser.parse_args()

    client = Minio(
        args.minio_url.replace("http://", "").replace("https://", ""),
        access_key=args.minio_access_key,
        secret_key=args.minio_secret_key,
        secure=args.minio_url.startswith("https"),
    )

    summary_key = f"results/{args.job_id}/summarize.json"
    response = client.get_object(args.minio_bucket, summary_key)
    summary_data = json.loads(response.read().decode("utf-8"))

    merged_text = summary_data.get("summaryMalay", "").strip()
    if not merged_text or merged_text == "Tiada transkripsi tersedia.":
        print(summary_key)
        return

    ollama_url = f"{args.ollama_host.rstrip('/')}/api/generate"
    prompt = f"""Role: Professional Malay Summarizer
Task: The text below is a concatenation of several summaries of different parts of a conversation.
Your job is to consolidate them into ONE coherent, well-structured summary in Malay.
Remove repetition, combine related points, keep it concise (2-3 paragraphs max).

Do not introduce facts, attendees, decisions, dates or action owners absent from the input.
Preserve uncertainty. The result remains a draft awaiting audio review.
Output MUST be valid JSON with the key "summary".

Concatenated Summaries:
{merged_text}
"""

    try:
        res = requests.post(ollama_url, json={
            "model": args.ollama_model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.0, "num_ctx": 32000, "num_predict": 4096}
        }, timeout=1800)
        res.raise_for_status()
        final_summary = json.loads(res.json().get("response", "{}")).get("summary", merged_text)
    except Exception as e:
        final_summary = merged_text

    summary_data["summaryMalay"] = final_summary
    summary_data["summaryEnglish"] = "Pending translation..."

    updated_json = json.dumps(summary_data, indent=2).encode("utf-8")
    client.put_object(args.minio_bucket, summary_key, io.BytesIO(updated_json), len(updated_json), content_type="application/json")
    minutes = {
        "jobId": args.job_id,
        "status": "draft_needs_audio_review",
        "sourceAudioKey": f"normalized/{args.job_id}/audio.wav",
        "claims": summary_data.get("claims", []),
        "rejectedClaimCount": summary_data.get("rejectedClaimCount", 0),
        "note": "Source IDs and exact quotes are validated; human audio review is still required.",
    }
    minutes_json = json.dumps(minutes, ensure_ascii=False, indent=2).encode("utf-8")
    client.put_object(args.minio_bucket, f"results/{args.job_id}/minutes.draft.json",
                      io.BytesIO(minutes_json), len(minutes_json), content_type="application/json")
    print(summary_key)


if __name__ == "__main__":
    main()
