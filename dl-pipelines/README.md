# DL Pipelines

Deep-learning and LLM training and inference workflows: pretraining, fine-tuning, and inference optimization.

| Project | What it does | Stack | Status |
|---|---|---|---|
| [pretraining/jax-pretraining-workflow](pretraining/jax-pretraining-workflow) | JAX/Flax NNX MiniGPT (~3.5M parameters) pretrained from scratch on TinyStories with custom BPE, checkpoints, loss curves, and Gradio inference. | JAX/Flax NNX · Orbax · Gradio | Implemented |
| [fine-tuning/gemma-3-finetuning](fine-tuning/gemma-3-finetuning) | Parameter-efficient Gemma 3 fine-tuning with Unsloth, 4-bit loading, and LoRA on the FineTome-100k conversational dataset. | Unsloth · LoRA · Transformers | Implemented |
| [inference/llm-inference-lab](inference/llm-inference-lab) | CPU SmolLM chat and inference observatory with prefill/decode telemetry, live KV-cache measurement, and speculative decoding over SSE. | PyTorch · Transformers · FastAPI · JS | Implemented |

## Subcategories

- `pretraining/` — training models from scratch.
- `fine-tuning/` — adapting pretrained models with PEFT, LoRA, quantization, and instruction tuning.
- `inference/` — local inference optimization, telemetry, and serving experiments.
