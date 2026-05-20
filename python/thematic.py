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
        themes = []
    else:
        # 2. Call Ollama (Local AI) for Malay Thematic Analysis
        ollama_url = f"{args.ollama_host.rstrip('/')}/api/generate"
        prompt = f"""
        Role: Expert Content Analyst
        Task: Perform a deep thematic analysis of the provided transcription in Malay.
        
        Requirements (Identify 3-5 themes):
        1. Theme Title: A concise name for the theme in Malay.
        2. Description: A detailed paragraph explaining how this theme appears in the transcript (in Malay).
        3. Points/Sub-themes: A list of specific keywords, events, or entities mentioned in the text related to this theme (in Malay).
        
        Output MUST be in this exact JSON structure:
        {{
          "themes": [
            {{
              "theme": "...",
              "description": "...",
              "points": ["point1", "point2"]
            }}
          ]
        }}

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
            raw_themes = json.loads(res.json().get("response", "{}")).get("themes", [])
            themes = []
            for t in raw_themes:
                themes.append({
                    "themeMalay": t.get("theme", "N/A"),
                    "descriptionMalay": t.get("description", "N/A"),
                    "pointsMalay": t.get("points", []),
                    "themeEnglish": "Pending...",
                    "descriptionEnglish": "Pending...",
                    "pointsEnglish": []
                })
        except Exception as e:
            themes = [{"themeMalay": "Error", "descriptionMalay": str(e), "pointsMalay": []}]

    # 3. Save to thematic.json
    thematic_payload = {
        "jobId": args.job_id,
        "themes": themes,
        "model": args.ollama_model
    }
    
    thematic_json = json.dumps(thematic_payload, indent=2).encode("utf-8")
    thematic_key = f"results/{args.job_id}/thematic.json"
    client.put_object(args.minio_bucket, thematic_key, io.BytesIO(thematic_json), len(thematic_json), content_type="application/json")
    print(thematic_key)

if __name__ == "__main__":
    main()
