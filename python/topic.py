import argparse
import json
import io
import requests
from minio import Minio
from transcript_storage import load_transcript
from transcript_acceptance import analysis_segments

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--transcript-key")
    parser.add_argument("--chunk-key")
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

    # 1. Determine input source: full transcript or single chunk
    is_chunk_mode = bool(args.chunk_key)
    transcript_key = args.chunk_key if is_chunk_mode else args.transcript_key

    transcript_data = load_transcript(client, args.minio_bucket, transcript_key)

    if is_chunk_mode:
        segments = analysis_segments(transcript_data.get("segments", []))
        chunk_index = transcript_data.get("chunkIndex", 1)
        total_chunks = transcript_data.get("totalChunks", 1)
        full_text = "\n".join(
            f"{s.get('speaker', 'Speaker')}: {s.get('text', '')}" for s in segments
        )
    else:
        segments = analysis_segments(transcript_data.get("segments", []))
        chunk_index = None
        total_chunks = None
        full_text = "\n".join(
            f"{s.get('speaker', 'Speaker')}: {s.get('text', '')}" for s in segments
        )

    # Build segment timeline for reference
    segment_timeline = []
    for seg in segments:
        segment_timeline.append({
            "start": seg.get("startSeconds", 0),
            "end": seg.get("endSeconds", 0),
            "speaker": seg.get("speaker", "Unknown"),
            "text": seg.get("text", "")
        })

    if not segments or not full_text:
        topics = []
    else:
        # 2. Build segment context for the prompt
        segment_text = ""
        for seg in segment_timeline:
            segment_text += f"[{seg['start']:.1f}s - {seg['end']:.1f}s] {seg['speaker']}: {seg['text']}\n"

        # 3. Call Ollama for topic extraction
        ollama_url = f"{args.ollama_host.rstrip('/')}/api/generate"
        prompt = f"""Role: Content Topic Analyst
Task: Analyze the conversation transcription and identify distinct topics discussed.

For each main topic detected, provide:
1. "titleMalay": A concise name for the topic in Malay
2. "start": The start timestamp (in seconds) of the first segment where this topic begins
3. "summaryMalay": A brief summary (1-2 sentences) in Malay explaining what was discussed in this topic
4. "subtopics" (optional): An array of subtopics discussed within this main topic. Each subtopic has:
   - "titleMalay": Name of the subtopic in Malay
   - "start": The start timestamp (in seconds) where this subtopic begins
   - "summaryMalay": A brief summary (1 sentence) in Malay explaining what was discussed

Output MUST be in this exact JSON structure:
{{
  "topics": [
    {{
      "titleMalay": "...",
      "start": <timestamp_in_seconds>,
      "summaryMalay": "...",
      "subtopics": [
        {{
          "titleMalay": "...",
          "start": <timestamp_in_seconds>,
          "summaryMalay": "..."
        }}
      ]
    }}
  ]
}}

Important: Use the actual timestamps from the conversation. The first topic typically starts at 0.
If there are no clear subtopics for a topic, omit the "subtopics" field entirely.
Extract all distinct topics from the conversation thoroughly — do not limit to a small number.

Transcription with Timestamps:
{segment_text}"""

        try:
            res = requests.post(ollama_url, json={
                "model": args.ollama_model,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.3, "num_ctx": 32000, "num_predict": 8192}
            }, timeout=1800)
            res.raise_for_status()
            raw = json.loads(res.json().get("response", "{}"))
            raw_topics = raw.get("topics", [])

            # Validate and clean topics
            topics = []
            for t in raw_topics:
                entry = {
                    "titleMalay": t.get("titleMalay", t.get("title", "Unknown")),
                    "start": t.get("start", 0),
                    "summaryMalay": t.get("summaryMalay", t.get("summary", ""))
                }
                raw_subtopics = t.get("subtopics")
                if raw_subtopics and isinstance(raw_subtopics, list) and len(raw_subtopics) > 0:
                    cleaned_subtopics = []
                    for st in raw_subtopics:
                        st_title = st.get("titleMalay", st.get("title"))
                        if st_title:
                            cleaned_subtopics.append({
                                "titleMalay": st_title,
                                "start": st.get("start", entry["start"]),
                                "summaryMalay": st.get("summaryMalay", st.get("summary", ""))
                            })
                    if cleaned_subtopics:
                        entry["subtopics"] = cleaned_subtopics
                topics.append(entry)
        except Exception as e:
            topics = [{"title": "Error", "start": 0, "summary": str(e)}]

    # 4. Save — per-chunk or full result
    if is_chunk_mode:
        topic_key = f"results/{args.job_id}/chunks/topics_chunk_{chunk_index}.json"
    else:
        topic_key = f"results/{args.job_id}/topic.json"

    topic_payload = {
        "jobId": args.job_id,
        "topics": topics,
        "model": args.ollama_model
    }
    if is_chunk_mode:
        topic_payload["chunkIndex"] = chunk_index
        topic_payload["totalChunks"] = total_chunks

    topic_json = json.dumps(topic_payload, indent=2, ensure_ascii=False).encode("utf-8")
    client.put_object(args.minio_bucket, topic_key, io.BytesIO(topic_json), len(topic_json), content_type="application/json")
    print(topic_key)

if __name__ == "__main__":
    main()
