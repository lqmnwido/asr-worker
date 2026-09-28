import os
import sys
import warnings

# Silence all warnings (FutureWarning, UserWarning, etc.)
warnings.filterwarnings("ignore")
os.environ["PYTHONWARNINGS"] = "ignore"
os.environ["KMP_WARNINGS"] = "0"
os.environ["TRITON_DEBUG"] = "0"

from dotenv import load_dotenv

# Load environment variables before ANY other imports
script_dir = os.path.dirname(os.path.abspath(__file__))
# ... (rest of path logic)
env_paths = [
    os.path.join(os.getcwd(), '.env'),
    os.path.join(script_dir, '.env'),
    os.path.join(script_dir, '..', '.env'),
    os.path.join(script_dir, '..', '..', '.env')
]

for p in env_paths:
    if os.path.exists(p):
        load_dotenv(dotenv_path=p)
        sys.stderr.write(f"--- Loaded .env from: {p} ---\n")
        break

if 'GITHUB_TOKEN' in os.environ:
    sys.stderr.write(f"--- GITHUB_TOKEN found in environment (starts with: {os.environ['GITHUB_TOKEN'][:4]}...) ---\n")
else:
    sys.stderr.write("--- GITHUB_TOKEN NOT FOUND in environment ---\n")

if 'HF_TOKEN' in os.environ:
    token = os.environ['HF_TOKEN']
    os.environ['HUGGING_FACE_HUB_TOKEN'] = token
    try:
        from huggingface_hub import login
        login(token=token)
    except ImportError:
        pass
    sys.stderr.write(f"--- HF_TOKEN Authenticated: {token[:8]}... ---\n")
else:
    sys.stderr.write("--- HF_TOKEN NOT FOUND ---\n")

import json
import torch
import torch.hub

# --- BYPASS GITHUB API RATE LIMITS ---
# torch.hub._validate_not_a_forked_repo makes an API call to GitHub that often gets rate-limited.
# We skip this check to avoid 403 Forbidden errors.
try:
    torch.hub._validate_not_a_forked_repo = lambda *args, **kwargs: True
    sys.stderr.write("--- GitHub API validation bypass applied ---\n")
except Exception:
    pass
# -------------------------------------

import logging
import numpy as np
import soundfile as sf
import io
from minio import Minio
from faster_whisper import WhisperModel
from speechbrain.inference.speaker import EncoderClassifier
from sklearn.cluster import AgglomerativeClustering

# Configure minimal logging to stderr so it doesn't interfere with stdout pipes
logging.basicConfig(level=logging.ERROR)
logging.getLogger("speechbrain").setLevel(logging.ERROR)
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)

# -----------------------------
# MODEL INITIALIZATION (Once)
# -----------------------------
is_cuda = torch.cuda.is_available()
whisper_device = "cuda" if is_cuda else "cpu"
speechbrain_device = "cuda:0" if is_cuda else "cpu"
compute_type = "int8_float16" if is_cuda else "int8"

# 1. Faster-Whisper (Turbo is better for CPU, Large-v3 for GPU)
model_name = os.environ.get("WHISPER_MODEL", "medium" if not is_cuda else "turbo")
sys.stderr.write(f"--- Initializing Whisper Model: {model_name} on {whisper_device} ---\n")
whisper_model = WhisperModel(model_name, device=whisper_device, compute_type=compute_type)

# 2. SpeechBrain Diarization
encoder = EncoderClassifier.from_hparams(
    source="speechbrain/spkrec-ecapa-voxceleb",
    run_opts={"device": speechbrain_device}
)

# 3. Silero VAD
sys.stderr.write("--- Loading Silero VAD ---\n")
try:
    vad_model, utils = torch.hub.load(repo_or_dir='snakers4/silero-vad',
                                      model='silero_vad',
                                      force_reload=False,
                                      onnx=False,
                                      trust_repo=True)
except Exception as e:
    sys.stderr.write(f"--- CRITICAL: Failed to load Silero VAD: {str(e)} ---\n")
    raise e

(get_speech_timestamps, _, _, _, _) = utils
vad_model.to(speechbrain_device)

# -----------------------------
# GLOBAL SPEAKER GALLERY (across chunks)
# -----------------------------
# Maintains running centroids per speaker across all chunks in a job.
# Reset for each new job (when chunk_index == 1).
speaker_gallery = {}       # {speaker_id: centroid_embedding}
next_speaker_id = 1
SPEAKER_SIMILARITY_THRESHOLD = float(os.environ.get("SPEAKER_SIMILARITY_THRESHOLD", "0.50"))


def match_or_create_speaker(embedding):
    """
    Given an L2-normalized embedding, either:
    - Returns an existing speaker ID if cosine similarity >= threshold
    - Creates a new speaker ID otherwise
    Updates the running centroid on match (exponential moving average).
    """
    global speaker_gallery, next_speaker_id

    if not speaker_gallery:
        sid = f"Speaker_{next_speaker_id}"
        next_speaker_id += 1
        speaker_gallery[sid] = embedding.copy()
        return sid

    best_sid = None
    best_sim = -1.0
    for sid, centroid in speaker_gallery.items():
        sim = float(np.dot(embedding, centroid))  # cosine = dot product for L2-normed vectors
        if sim > best_sim:
            best_sim = sim
            best_sid = sid

    if best_sim >= SPEAKER_SIMILARITY_THRESHOLD and best_sid is not None:
        # Running EMA update: smooth centroid drift over time
        speaker_gallery[best_sid] = speaker_gallery[best_sid] * 0.7 + embedding * 0.3
        speaker_gallery[best_sid] /= (np.linalg.norm(speaker_gallery[best_sid]) + 1e-6)
        return best_sid

    # Below threshold — new speaker
    sid = f"Speaker_{next_speaker_id}"
    next_speaker_id += 1
    speaker_gallery[sid] = embedding.copy()
    return sid


def reset_speaker_gallery():
    """Reset gallery for a new job."""
    global speaker_gallery, next_speaker_id
    speaker_gallery = {}
    next_speaker_id = 1


def deduplicate_repetitions(text, max_repeat=3):
    """
    Collapse consecutive repeated words/phrases — a common Whisper hallucination.
    Handles Malay, English (Manglish), and Arabic script by using token-level
    comparison rather than regex word boundaries.

    Examples:
      "takut, takut, takut, takut"  -> "takut"
      "Puan Puan Puan Puan"         -> "Puan"
      "warahmatullahi warahmatullahi warahmatullahi" -> "warahmatullahi"
      "Laki-laki-laki-laki-laki..." -> "Laki-laki"  (hyphenated reduplication)
    """
    import re

    # Tokenize: split on whitespace, keep punctuation attached to tokens
    tokens = text.split()
    if len(tokens) < max_repeat + 1:
        # Still run Phase 0 for internal hyphenated repetition in short texts
        tokens = [_collapse_hyphenated(t) for t in tokens]
        return " ".join(tokens)

    # Phase 0: Collapse hyphenated repetition within a single token.
    # Malay uses hyphenated reduplication (e.g. "laki-laki", "kupu-kupu").
    # The model sometimes stutters: "Laki-laki-laki-laki-laki..." — a single
    # hyphen-combined token repeated many times.
    tokens = [_collapse_hyphenated(t) for t in tokens]

    # Phase 1: Collapse consecutive identical single tokens
    collapsed = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        # Normalise for comparison (lowercase, strip trailing punctuation)
        key = token.lower().rstrip(",.;!?")
        count = 1
        while i + count < len(tokens):
            next_key = tokens[i + count].lower().rstrip(",.;!?")
            if next_key == key:
                count += 1
            else:
                break
        # Keep at most max_repeat occurrences
        collapsed.extend([token] * min(count, max_repeat))
        i += count

    if len(collapsed) == len(tokens) and collapsed == tokens:
        return text  # no change

    # Phase 2: Collapse consecutive repeated 2-to-3-token phrases
    for n in (3, 2):
        i = 0
        while i + n <= len(collapsed):
            phrase_tokens = collapsed[i:i + n]
            phrase_lower = [t.lower().rstrip(",.;!?") for t in phrase_tokens]
            repeat_start = i + n
            repeat_count = 1
            while repeat_start + n <= len(collapsed):
                next_phrase = collapsed[repeat_start:repeat_start + n]
                next_lower = [t.lower().rstrip(",.;!?") for t in next_phrase]
                if next_lower == phrase_lower:
                    repeat_count += 1
                    repeat_start += n
                else:
                    break
            if repeat_count > max_repeat:
                del collapsed[i + n:repeat_start]
            i += n

    result = " ".join(collapsed)
    # Clean extra spaces around punctuation that might result from collapsing
    result = re.sub(r'\s+([,.;!?])', r'\1', result)
    return result


def _collapse_hyphenated(token):
    """
    Collapse a single token containing repeated hyphenated parts.

    Malay uses hyphenated reduplication (e.g. "laki-laki", "kupu-kupu",
    "jalan-jalan"), but never more than 2 parts.  When the ASR model
    hallucinates it can produce long chains like
    "Laki-laki-laki-laki-laki-laki." — detect this and collapse to
    the valid 2-part form.
    """
    # Strip trailing punctuation for analysis
    stripped = token.rstrip(",.;!?:")
    parts = stripped.split('-')
    if len(parts) < 4:
        return token  # under the threshold for hallucination

    # Normalise all parts for comparison
    norm = [p.lower() for p in parts]
    if len(set(norm)) == 1:
        # All parts are the same — collapse to max 2
        collapsed = '-'.join([parts[0]] * min(len(parts), 2))
    elif len(set(norm)) == 2 and norm[0] == norm[1] and norm[1] != norm[2]:
        # Alternating two-part pattern "x-y-x-y-x-y" — collapse to "x-y"
        # e.g. "pergi-balik-pergi-balik-pergi-balik" -> "pergi-balik"
        collapsed = '-'.join([parts[0], parts[1]])
    else:
        return token

    # Re-append any trailing punctuation that was stripped
    punctuation = token[len(stripped):]
    return collapsed + punctuation


def process_task(task):
    action = task.get("action")

    if action == "transcribe":
        audio_path = task["audio_path"]
        offset = task.get("start_offset", 0.0)

        # Ensure we catch potential initialization errors early
        try:
            segments, info = whisper_model.transcribe(
                audio_path,
                beam_size=5,
                best_of=5,
                language="None",
                temperature=[0.0, 0.2],
                vad_filter=True,
                vad_parameters=dict(
                    min_silence_duration_ms=1000,
                    threshold=0.25,
                    speech_pad_ms=400,
                ),
                condition_on_previous_text=False,
                initial_prompt=(
                    "Ini adalah perbualan Malaysia. Contoh ayat: "
                    "Perbualan menggunakan dialek tempatan, bahasa pasar, dan istilah warisan Melayu asli. "
                    "Contoh perkataan: sireh tepak, hantaran, adat resam, orang Melayu, zaman dulu, "
                    "tak, nak, lah, ke, betul, okay, can. "
                    "Mengandungi ungkapan dari bahasa Arab seperti: Assalamualaikum, Alhamdulillah, InsyaAllah."
                ),
            )
        except Exception as e:
            return {"status": "error", "message": f"Whisper initialization error: {str(e)}"}

        results = []
        if segments is not None:
            # Known Whisper hallucinations (common in Malay models during silence/noise)
            known_hallucinations = {
                "terima kasih kerana menonton",
                "terima kasih telah menonton",
                "thank you for watching",
                "terima kasih",
                "terima kasih kerana menonton video ini",
            }
            try:
                for s in segments:
                    text = s.text.strip()
                    if not text:
                        continue
                    # Filter out known hallucinations
                    clean_text = text.lower().replace("!", "").replace(".", "").strip()
                    if clean_text in known_hallucinations:
                        continue

                    text = deduplicate_repetitions(text)
                    results.append({"start": s.start + offset, "end": s.end + offset, "text": text})
            except Exception as e:
                return {"status": "error", "message": f"Iteration error: {str(e)}"}
        else:
            sys.stderr.write("Warning: whisper_model.transcribe returned None\n")
            
        return {"status": "success", "segments": results}

    elif action == "diarize":
        audio_path = task["audio_path"]
        segments = json.loads(task["segments_json"])
        offset = task.get("start_offset", 0.0)
        chunk_index = task.get("chunk_index", 0)

        # Reset the speaker gallery on the first chunk of each job
        if chunk_index == 1:
            reset_speaker_gallery()
            sys.stderr.write(f"--- Speaker gallery reset for new job: {task.get('job_id', '?')} ---\n")

        audio, fs = sf.read(audio_path)
        if len(audio.shape) > 1: audio = np.mean(audio, axis=1)

        results = []
        for seg in segments:
            s_idx = max(0, int((seg['start'] - offset) * 16000))
            e_idx = min(len(audio), int((seg['end'] - offset) * 16000))
            chunk = audio[s_idx:e_idx]
            if len(chunk) < 160: continue

            t_chunk = torch.from_numpy(chunk).float().to(speechbrain_device)
            speech_ts = get_speech_timestamps(t_chunk, vad_model, sampling_rate=16000)

            if not speech_ts:
                seg["speaker"] = "SILENCE"
            else:
                # Concatenate only speech parts for cleaner embedding
                speech_parts = []
                for ts in speech_ts:
                    speech_parts.append(t_chunk[ts['start']:ts['end']])

                if not speech_parts:
                    seg["speaker"] = "SILENCE"
                else:
                    speech_audio = torch.cat(speech_parts)
                    # Minimum 200ms of speech for a valid embedding
                    if len(speech_audio) < 3200:
                        seg["speaker"] = "SILENCE"
                    else:
                        with torch.no_grad():
                            emb = encoder.encode_batch(speech_audio.unsqueeze(0)).squeeze().cpu().numpy()
                        embedding = emb / (np.linalg.norm(emb) + 1e-6)
                        seg["embedding"] = embedding.tolist()
                        # Cross-chunk gallery matching
                        seg["speaker"] = match_or_create_speaker(embedding)
            results.append(seg)

        sys.stderr.write(
            f"--- Gallery after chunk {chunk_index:03d}: "
            f"{len(speaker_gallery)} speaker(s) ---\n"
        )

        # Upload to MinIO
        client = Minio(task["minio_url"].replace("http://",""), task["minio_access_key"], task["minio_secret_key"], secure=False)
        data = json.dumps(results).encode("utf-8")
        result_key = f"embeddings/{task['job_id']}/chunk-{task['chunk_index']:03d}.json"
        client.put_object(task["minio_bucket"], result_key, io.BytesIO(data), len(data))
        return {"status": "success", "key": result_key}

    return {"status": "error", "message": "Unknown action"}

# -----------------------------
# MAIN LOOP (Wait for commands)
# -----------------------------
if __name__ == "__main__":
    # Signal to Java that models are ready
    print(json.dumps({"status": "ready"}), flush=True)

    for line in sys.stdin:
        try:
            task = json.loads(line)
            response = process_task(task)
            print(json.dumps(response), flush=True)
        except Exception as e:
            print(json.dumps({"status": "error", "message": str(e)}), flush=True)
