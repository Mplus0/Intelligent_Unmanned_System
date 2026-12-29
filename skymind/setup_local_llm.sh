#!/usr/bin/env bash
# Download a public quantized model for offline inference; no API key needed.
set -eu
cd "$(dirname "$0")"
mkdir -p .models
MODEL=.models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf
URL=https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf
EXPECTED=3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597
check() { [ -f "$MODEL" ] && echo "$EXPECTED  $MODEL" | shasum -a 256 -c -; }
if ! check; then
    curl -fL --retry 3 -C - -o "$MODEL" "$URL"
    check
fi
if ! command -v llama-server >/dev/null 2>&1; then
    printf '%s\n' 'llama-server is required (llama.cpp). https://github.com/ggml-org/llama.cpp/releases' >&2
    exit 1
fi
exec llama-server -m "$MODEL" --alias skymind-local --host 127.0.0.1 --port 8080 --jinja --reasoning off --parallel 1 -c 8192 -t "${SKYMIND_LLM_THREADS:-4}"
