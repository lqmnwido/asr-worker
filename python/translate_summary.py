import argparse
import json
import io
import requests
from minio import Minio


def translate_text(text, target_lang, ollama_url, model):
    """Translate a single Malay text to English via Ollama."""
    if not text or text.strip() == "":
        return ""
    prompt = f"""Role: Professional Translator (Malay to English)
Task: Translate the following Malay text into clear, professional English.
Output ONLY the translated text, no explanations, no JSON formatting.

Malay: {text}
English:"""

    try:
        res = requests.post(ollama_url, json={
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": 4096}
        }, timeout=1800)
        res.raise_for_status()
        return res.json().get("response", text).strip()
    except Exception:
        return text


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

    ollama_url = f"{args.ollama_host.rstrip('/')}/api/generate"

    # 2. Translate
    translated = translate_text(summary_ms, "English", ollama_url, args.ollama_model)
    summary_data["summaryEnglish"] = translated

    # 3. Save updated summarize.json
    updated_json = json.dumps(summary_data, indent=2).encode("utf-8")
    client.put_object(args.minio_bucket, summary_key, io.BytesIO(updated_json), len(updated_json), content_type="application/json")
    print(summary_key)


if __name__ == "__main__":
    main()
