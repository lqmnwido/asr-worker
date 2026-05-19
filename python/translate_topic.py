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
            "options": {"temperature": 0.1, "num_predict": 256}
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

    # 1. Download existing topic.json
    topic_key = f"results/{args.job_id}/topic.json"
    try:
        response = client.get_object(args.minio_bucket, topic_key)
        topic_data = json.loads(response.read().decode("utf-8"))
    except Exception as e:
        print(f"Error loading topic data: {str(e)}")
        return

    topics = topic_data.get("topics", [])
    if not topics:
        print(topic_key)
        return

    ollama_url = f"{args.ollama_host.rstrip('/')}/api/generate"

    # 2. Translate each topic and subtopic
    for topic_obj in topics:
        # Translate main topic title and summary
        title_ms = topic_obj.get("titleMalay", "")
        summary_ms = topic_obj.get("summaryMalay", "")

        if title_ms:
            topic_obj["titleEnglish"] = translate_text(title_ms, "English", ollama_url, args.ollama_model)
        else:
            topic_obj["titleEnglish"] = ""

        if summary_ms:
            topic_obj["summaryEnglish"] = translate_text(summary_ms, "English", ollama_url, args.ollama_model)
        else:
            topic_obj["summaryEnglish"] = ""

        # Translate subtopics
        subtopics = topic_obj.get("subtopics", [])
        for sub in subtopics:
            sub_title_ms = sub.get("titleMalay", "")
            sub_summary_ms = sub.get("summaryMalay", "")

            if sub_title_ms:
                sub["titleEnglish"] = translate_text(sub_title_ms, "English", ollama_url, args.ollama_model)
            else:
                sub["titleEnglish"] = ""

            if sub_summary_ms:
                sub["summaryEnglish"] = translate_text(sub_summary_ms, "English", ollama_url, args.ollama_model)
            else:
                sub["summaryEnglish"] = ""

    # 3. Save updated topic.json
    updated_json = json.dumps(topic_data, indent=2, ensure_ascii=False).encode("utf-8")
    client.put_object(args.minio_bucket, topic_key, io.BytesIO(updated_json), len(updated_json), content_type="application/json")
    print(topic_key)


if __name__ == "__main__":
    main()
