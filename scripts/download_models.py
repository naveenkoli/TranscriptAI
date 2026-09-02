"""TranscriptAI — Model Downloader Script

This utility helps users download local GGUF models (Mistral-7B / Qwen-14B) for local LLM inference.
Note: Standard Faster-Whisper, Hugging Face BART/T5 models auto-download on first app launch!
"""

import sys
import os
from pathlib import Path

# Project Root
PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = PROJECT_ROOT / "models"


def ensure_huggingface_hub():
    """Ensure huggingface_hub is installed."""
    try:
        from huggingface_hub import hf_hub_download
        return hf_hub_download
    except ImportError:
        print("[!] Installing 'huggingface_hub' dependency...")
        import subprocess
        subprocess.check_call([sys.executable, "-m", "pip", "install", "huggingface-hub"])
        from huggingface_hub import hf_hub_download
        return hf_hub_download


def download_mistral_7b():
    """Download Mistral-7B-Instruct-v0.3-Q4_K_M.gguf (~4.37 GB)."""
    hf_hub_download = ensure_huggingface_hub()
    dest_dir = MODELS_DIR / "Mistral7b"
    dest_dir.mkdir(parents=True, exist_ok=True)
    filename = "Mistral-7B-Instruct-v0.3-Q4_K_M.gguf"
    repo_id = "bartowski/Mistral-7B-Instruct-v0.3-GGUF"

    print(f"\n[+] Target Destination: {dest_dir / filename}")
    print(f"[+] Downloading {filename} from {repo_id}...")
    
    path = hf_hub_download(
        repo_id=repo_id,
        filename=filename,
        local_dir=str(dest_dir),
        local_dir_use_symlinks=False
    )
    print(f"\n[✔] Download Complete! Model saved at:\n    {path}\n")


def download_qwen_14b():
    """Download Qwen2.5-14B-Instruct Q4_K_M split files (~9 GB total)."""
    hf_hub_download = ensure_huggingface_hub()
    dest_dir = MODELS_DIR / "qwen14b"
    dest_dir.mkdir(parents=True, exist_ok=True)
    repo_id = "Qwen/Qwen2.5-14B-Instruct-GGUF"
    files = [
        "qwen2.5-14b-instruct-q4_k_m-00001-of-00003.gguf",
        "qwen2.5-14b-instruct-q4_k_m-00002-of-00003.gguf",
        "qwen2.5-14b-instruct-q4_k_m-00003-of-00003.gguf",
    ]

    print(f"\n[+] Target Destination: {dest_dir}")
    print(f"[+] Downloading 3 split GGUF files from {repo_id}...")

    for fname in files:
        print(f"\n  --> Downloading {fname}...")
        hf_hub_download(
            repo_id=repo_id,
            filename=fname,
            local_dir=str(dest_dir),
            local_dir_use_symlinks=False
        )
    print(f"\n[✔] Download Complete! All split files saved to:\n    {dest_dir}\n")


def main():
    print("=" * 60)
    print("      🎙️ TranscriptAI — Local Model Setup & Downloader      ")
    print("=" * 60)
    print("\nTranscriptAI Model Information:")
    print(" - Faster-Whisper models (e.g. distil-large-v3, tiny): Auto-download on demand")
    print(" - Local BART/T5 NLP models: Auto-download on demand")
    print(" - OpenAI GPT-4o-mini: Requires OPENAI_API_KEY in .env (no download needed)")
    print(" - GGUF Local LLMs (Optional for offline deep analysis): Manual download below\n")

    print("Available GGUF Local LLM Options:")
    print("  [1] Mistral-7B-Instruct-v0.3 (Q4_K_M, ~4.4 GB)  - Recommended (Fast & Accurate)")
    print("  [2] Qwen2.5-14B-Instruct (Q4_K_M, ~9.0 GB)     - Highest Quality (Requires >16GB RAM)")
    print("  [3] Skip / Exit\n")

    if len(sys.argv) > 1:
        choice = sys.argv[1].strip()
    else:
        choice = input("Select an option [1-3]: ").strip()

    if choice == "1":
        download_mistral_7b()
    elif choice == "2":
        download_qwen_14b()
    elif choice == "3":
        print("\nSkipping GGUF model download. TranscriptAI will fallback to GPT-4o-mini or local BART/T5.\n")
    else:
        print("Invalid choice. Exiting.")


if __name__ == "__main__":
    main()
