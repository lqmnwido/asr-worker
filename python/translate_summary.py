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

    # 1. Download existing summarize.json
    summary_key = f"results/{args.job_id}/summarize.json"
    try:
        response = client.get_object(args.minio_bucket, summary_key)
        summary_data = json.loads(response.read().decode("utf-8"))
    except Exception as e:
        print(f"Error loading summary: {str(e)}")
        return

    summary_ms = summary_data.get("summaryMalay", "")
    if not summary_ms or "Error" in summary_ms:
        print(summary_key)
        return

    # 2. Translate Malay Summary to English
    prompt = f"""
    Role: Professional Translator (Malay to English)
    Task: Translate the following Malay summary into clear, professional English.
    
    Requirements:
    1. Maintain exact meaning.
    2. Output MUST be in valid JSON format with the key "summaryEnglish".
    3. Do NOT include any Malay words in the translation.
    
    Malay Text:
    {summary_ms}
    """

    ollama_url = f"{args.ollama_host.rstrip('/')}/api/generate"
    payload = {
        "model": args.ollama_model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.1,
            "num_predict": 1024
        }
    }

    try:
        res = requests.post(ollama_url, json=payload, timeout=1800)
        res.raise_for_status()
        translated_text = json.loads(res.json().get("response", "{}")).get("summaryEnglish", "Failed to translate.")
        summary_data["summaryEnglish"] = translated_text
    except Exception as e:
        summary_data["summaryEnglish"] = f"Translation Error: {str(e)}"

    # 3. Save updated summarize.json
    updated_json = json.dumps(summary_data, indent=2).encode("utf-8")
    client.put_object(args.minio_bucket, summary_key, io.BytesIO(updated_json), len(updated_json), content_type="application/json")
    print(summary_key)

if __name__ == "__main__":
    main()
