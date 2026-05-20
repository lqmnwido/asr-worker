import argparse
import json
import os
import io
import requests
from minio import Minio

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--transcript-key", required=True)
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

    # 1. Download transcript
    response = client.get_object(args.minio_bucket, args.transcript_key)
    transcript_data = json.loads(response.read().decode("utf-8"))
    full_text = transcript_data.get("text", "").strip()

    if not full_text:
        summary_ms = "Tiada transkripsi tersedia."
    else:
        # 2. Call Ollama (Local AI) for Malay Summary
        ollama_url = f"{args.ollama_host.rstrip('/')}/api/generate"
        prompt = f"""
        Role: Professional Malay Summarizer
        Task: Analyze the transcription and create a detailed summary in Malay.
        
        Requirements:
        1. The summary must be exactly one detailed and cohesive paragraph.
        2. Focus on key themes, speakers, and important takeaways.
        3. Output MUST be in valid JSON format with the key "summary".
        
        Transcription:
        {full_text}
        """

        try:
            res = requests.post(ollama_url, json={
                "model": args.ollama_model,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.4, "num_ctx": 32000, "num_predict": 4096}
            }, timeout=1800)
            res.raise_for_status()
            summary_ms = json.loads(res.json().get("response", "{}")).get("summary", "Gagal menjana ringkasan.")
        except Exception as e:
            summary_ms = f"Error: {str(e)}"

    # 3. Save to summarize.json
    summary_payload = {
        "jobId": args.job_id,
        "summaryMalay": summary_ms,
        "summaryEnglish": "Pending translation...",
        "model": args.ollama_model
    }
    
    summary_json = json.dumps(summary_payload, indent=2).encode("utf-8")
    summary_key = f"results/{args.job_id}/summarize.json"
    client.put_object(args.minio_bucket, summary_key, io.BytesIO(summary_json), len(summary_json), content_type="application/json")
    print(summary_key)

if __name__ == "__main__":
    main()
