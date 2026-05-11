import os
import sys
import warnings

# Silence all warnings (FutureWarning, UserWarning, etc.)
warnings.filterwarnings("ignore")
os.environ["PYTHONWARNINGS"] = "ignore"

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
        break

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

sys.stderr.write(f"[PY] init start | cuda={is_cuda} | whisper_device={whisper_device} | speechbrain_device={speechbrain_device} | compute_type={compute_type}\n")
sys.stderr.flush()

# 1. Faster-Whisper Large-v3
whisper_model = WhisperModel("large-v3", device=whisper_device, compute_type=compute_type)
whisper_model = WhisperModel("large-v3", device=whisper_device, compute_type=compute_type)
sys.stderr.write("[PY] Faster-Whisper loaded: large-v3\n")
sys.stderr.flush()

# 2. SpeechBrain Diarization
encoder = EncoderClassifier.from_hparams(
    source="speechbrain/spkrec-ecapa-voxceleb",
    run_opts={"device": speechbrain_device}
)
sys.stderr.write("[PY] SpeechBrain encoder loaded: spkrec-ecapa-voxceleb\n")
sys.stderr.flush()

# 3. Silero VAD
vad_model, utils = torch.hub.load(repo_or_dir='snakers4/silero-vad',
                                  model='silero_vad',
                                  force_reload=False,
                                  onnx=False,
                                  trust_repo=True)
(get_speech_timestamps, _, _, _, _) = utils
vad_model.to(speechbrain_device)
sys.stderr.write("[PY] Silero VAD loaded and moved to device\n")
sys.stderr.flush()

def process_task(task):
    action = task.get("action")
    
    if action == "transcribe":
        audio_path = task["audio_path"]
        offset = task.get("start_offset", 0.0)
        # Using vad_filter=True to ignore silent/noisy parts that cause hallucinations
        # Using condition_on_previous_text=False to prevent "hallucination loops"
        # Using initial_prompt to better handle Malay-English code-switching (Manglish)
        segments, info = whisper_model.transcribe(
            audio_path, 
            beam_size=5, 
            language="ms",
            temperature=0.0,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=1000),
            condition_on_previous_text=False,
            initial_prompt="This is a Malaysian conversation, it might contain Manglish like 'boleh', 'tak', 'okay', 'can', 'lah'."
        )
        results = [{"start": s.start + offset, "end": s.end + offset, "text": s.text.strip()} for s in segments]
        return {"status": "success", "segments": results}

    elif action == "diarize":
        audio_path = task["audio_path"]
        segments_json = task.get("segments_json")
        
        # Guard: null/empty segments
        if not segments_json:
            return {"status": "success", "key": None, "message": "No segments to diarize"}
        
        segments = json.loads(segments_json)
        
        # Guard: json.loads("null") returns None
        if segments is None:
            return {"status": "success", "key": None, "message": "segments_json was null"}
        
        if not isinstance(segments, list):
            return {"status": "error", "message": f"segments_json must be array, got {type(segments).__name__}"}
            
        offset = task.get("start_offset", 0.0)
        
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
                            # SpeechBrain works best on ~2-4s, but can handle more.
                            # For very long segments, we'll just use the whole speech part.
                            emb = encoder.encode_batch(speech_audio.unsqueeze(0)).squeeze().cpu().numpy()
                        seg["embedding"] = (emb / (np.linalg.norm(emb) + 1e-6)).tolist()
                        seg["speaker"] = "Unknown"
            results.append(seg)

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
