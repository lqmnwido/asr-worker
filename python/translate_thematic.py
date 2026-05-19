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

    # 1. Download existing thematic.json
    thematic_key = f"results/{args.job_id}/thematic.json"
    try:
        response = client.get_object(args.minio_bucket, thematic_key)
        thematic_data = json.loads(response.read().decode("utf-8"))
    except Exception as e:
        print(f"Error loading thematic data: {str(e)}")
        return

    themes = thematic_data.get("themes", [])
    if not themes:
        print(thematic_key)
        return

    # 2. Translate Themes
    # For small models, translating one by one is safer
    for theme_obj in themes:
        prompt = f"""
        Role: Professional Translator (Malay to English)
        Task: Translate the following Malay thematic analysis data into English.
        
        Requirements:
        1. Output MUST be in valid JSON format.
        2. Translate "theme" and "description" and "points".
        
        Data to Translate:
        {{
            "theme": "{theme_obj.get('themeMalay', '')}",
            "description": "{theme_obj.get('descriptionMalay', '')}",
            "points": {json.dumps(theme_obj.get('pointsMalay', []))}
        }}
        """

        ollama_url = f"{args.ollama_host.rstrip('/')}/api/generate"
        payload = {
            "model": args.ollama_model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.1}
        }

        try:
            res = requests.post(ollama_url, json=payload, timeout=1800)
            res.raise_for_status()
            translated = json.loads(res.json().get("response", "{}"))
            theme_obj["themeEnglish"] = translated.get("theme", "N/A")
            theme_obj["descriptionEnglish"] = translated.get("description", "N/A")
            theme_obj["pointsEnglish"] = translated.get("points", [])
        except Exception:
            theme_obj["themeEnglish"] = "Translation Error"
            theme_obj["descriptionEnglish"] = "Failed to translate."
            theme_obj["pointsEnglish"] = []

    # 3. Save updated thematic.json
    updated_json = json.dumps(thematic_data, indent=2).encode("utf-8")
    client.put_object(args.minio_bucket, thematic_key, io.BytesIO(updated_json), len(updated_json), content_type="application/json")
    print(thematic_key)

if __name__ == "__main__":
    main()
