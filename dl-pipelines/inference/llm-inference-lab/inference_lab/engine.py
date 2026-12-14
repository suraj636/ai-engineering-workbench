"""Instrumented SmolLM inference engine.

The engine intentionally exposes three generation modes:

* ``no_cache``  - recompute the full prefix every token (slow, illustrative)
* ``cache``     - prefill once, then decode one token at a time
* ``speculative`` - a tiny draft model proposes tokens, the target verifies

All modes yield plain dictionaries so the FastAPI layer can stream them as
server-sent events without importing web code into the inference logic.
"""

from __future__ import annotations

import threading
import time
from typing import Iterator

import torch
from huggingface_hub import try_to_load_from_cache
from transformers import AutoModelForCausalLM, AutoTokenizer

from .cache import CacheStats, estimate_kv_bytes_per_token
from .config import EngineConfig
from .metrics import GenerationMetrics

_DTYPES = {
    "float32": torch.float32,
    "float16": torch.float16,
    "bfloat16": torch.bfloat16,
}


class ModelEngine:
    """Load SmolLM target/draft models and generate instrumented events."""

    def __init__(self, config: EngineConfig) -> None:
        self.config = config
        self.device = torch.device(config.device)
        self.status = "idle"
        self.status_message = "Not loaded"
        self.model = None
        self.tokenizer = None
        self.draft_model = None
        self.draft_tokenizer = None
        self.target_parameters: int | None = None
        self.draft_parameters: int | None = None
        self.warmup_ms: float = 0.0
        self.local_files_only: bool | None = None
        self._load_lock = threading.Lock()
        self._generate_lock = threading.Lock()
        self._loading = False
        self._loaded = False

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load_in_background(self) -> None:
        """Start model loading without blocking the web server startup."""

        if self._loaded or self._loading:
            return
        self._loading = True
        self.status = "loading"
        self.status_message = "Loading target model..."
        thread = threading.Thread(target=self._load, name="model-loader", daemon=True)
        thread.start()

    def _is_model_cached(self, model_id: str) -> bool:
        """Return True when the files we load are already in the HF cache."""

        required = ("config.json", "tokenizer.json", "model.safetensors")
        try:
            return all(
                isinstance(
                    try_to_load_from_cache(
                        model_id,
                        filename,
                        cache_dir=self.config.cache_dir,
                    ),
                    str,
                )
                for filename in required
            )
        except Exception:
            return False

    def _load(self) -> None:
        with self._load_lock:
            if self._loaded:
                return
            try:
                torch.set_num_threads(self.config.threads)
                dtype = _DTYPES.get(self.config.dtype_name, torch.float32)

                local_only = self.config.local_files_only
                if local_only is None:
                    local_only = self._is_model_cached(
                        self.config.target_model_id
                    ) and self._is_model_cached(self.config.draft_model_id)
                self.local_files_only = local_only

                self.status_message = "Loading tokenizer..."
                self.tokenizer = AutoTokenizer.from_pretrained(
                    self.config.target_model_id,
                    cache_dir=self.config.cache_dir,
                    local_files_only=local_only,
                )
                if self.tokenizer.pad_token_id is None:
                    self.tokenizer.pad_token = self.tokenizer.eos_token

                self.status_message = "Loading target model..."
                self.model = AutoModelForCausalLM.from_pretrained(
                    self.config.target_model_id,
                    dtype=dtype,
                    low_cpu_mem_usage=True,
                    cache_dir=self.config.cache_dir,
                    local_files_only=local_only,
                )
                self.model.to(self.device)
                self.model.eval()
                self.target_parameters = sum(
                    p.numel() for p in self.model.parameters()
                )

                self.status_message = "Loading draft model..."
                self.draft_model = AutoModelForCausalLM.from_pretrained(
                    self.config.draft_model_id,
                    dtype=dtype,
                    low_cpu_mem_usage=True,
                    cache_dir=self.config.cache_dir,
                    local_files_only=local_only,
                )
                self.draft_model.to(self.device)
                self.draft_model.eval()
                self.draft_parameters = sum(
                    p.numel() for p in self.draft_model.parameters()
                )
                self.draft_tokenizer = AutoTokenizer.from_pretrained(
                    self.config.draft_model_id,
                    cache_dir=self.config.cache_dir,
                    local_files_only=local_only,
                )

                # The first forward pass pages the weights in from disk and
                # initializes CPU kernels. Do it before reporting ready so the
                # first chat turn is not punished by a cold-start stall.
                self.status_message = "Warming up..."
                warm_start = time.perf_counter()
                self._warmup()
                self.warmup_ms = (time.perf_counter() - warm_start) * 1000.0

                self._loaded = True
                self.status = "ready"
                self.status_message = "Ready"
            except Exception as exc:  # noqa: BLE001 - surfaced in the UI
                self.status = "error"
                self.status_message = f"Model load failed: {exc}"
                self._loaded = False
            finally:
                self._loading = False

    def wait_until_ready(self, timeout: float | None = None) -> bool:
        """Block until loading finishes. Useful for CLI smoke tests."""

        start = time.perf_counter()
        while self.status == "loading":
            if timeout is not None and time.perf_counter() - start > timeout:
                return False
            time.sleep(0.1)
        return self.status == "ready"

    def _warmup(self) -> None:
        """Touch the cached, no-cache, and draft forward paths once."""

        if self.model is None or self.tokenizer is None:
            return
        warm_ids = self.tokenizer(
            "Hello",
            return_tensors="pt",
            add_special_tokens=False,
        ).input_ids.to(self.device)
        with torch.no_grad():
            self.model(warm_ids, use_cache=False)
            cached = self.model(warm_ids, use_cache=True)
            next_id = int(torch.argmax(cached.logits[:, -1, :], dim=-1).item())
            next_tensor = torch.tensor(
                [[next_id]],
                dtype=warm_ids.dtype,
                device=self.device,
            )
            self.model(
                next_tensor,
                past_key_values=cached.past_key_values,
                use_cache=True,
            )
            if self.draft_model is not None:
                self.draft_model(warm_ids, use_cache=False)

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------

    def status_dict(self) -> dict:
        """Return model/runtime metadata for the frontend."""

        cfg = getattr(self.model, "config", None) if self.model else None
        hidden_size = int(getattr(cfg, "hidden_size", 0) or 0)
        num_heads = int(getattr(cfg, "num_attention_heads", 0) or 0)
        num_kv_heads = int(
            getattr(cfg, "num_key_value_heads", num_heads) or num_heads
        )
        head_dim = hidden_size // num_heads if num_heads else 0
        layers = int(getattr(cfg, "num_hidden_layers", 0) or 0)
        kv_bytes = (
            estimate_kv_bytes_per_token(layers, num_kv_heads, head_dim)
            if layers and head_dim
            else 0
        )

        return {
            "status": self.status,
            "message": self.status_message,
            "model": self.config.target_model_id,
            "draft_model": self.config.draft_model_id,
            "device": str(self.device),
            "threads": self.config.threads,
            "dtype": self.config.dtype_name,
            "target_parameters": self.target_parameters,
            "draft_parameters": self.draft_parameters,
            "warmup_ms": self.warmup_ms,
            "local_files_only": self.local_files_only,
            "vocab_size": int(getattr(cfg, "vocab_size", 0) or 0),
            "max_position_embeddings": int(
                getattr(cfg, "max_position_embeddings", 0) or 0
            ),
            "layers": layers,
            "num_kv_heads": num_kv_heads,
            "head_dim": head_dim,
            "kv_bytes_per_token": kv_bytes,
            "kv_mib_per_1024_tokens": (
                kv_bytes * 1024 / (1024 * 1024) if kv_bytes else 0.0
            ),
        }

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------

    def generate_chat(
        self,
        messages: list[dict],
        max_new_tokens: int = 64,
        temperature: float = 0.7,
        top_p: float = 0.9,
        use_cache: bool = True,
        speculative: bool = False,
        draft_tokens: int = 3,
    ) -> Iterator[dict]:
        """Generate a chat response and yield streaming events."""

        if self.status != "ready" or self.model is None or self.tokenizer is None:
            raise RuntimeError("Model is not loaded")

        if not messages:
            raise ValueError("messages cannot be empty")

        max_new_tokens = max(1, min(256, int(max_new_tokens)))
        temperature = max(0.0, min(2.0, float(temperature)))
        top_p = max(0.0, min(1.0, float(top_p)))
        draft_tokens = max(1, min(8, int(draft_tokens)))

        # The custom speculative loop verifies with greedy argmax. Keep the
        # comparison honest rather than mixing sampled tokens into verification.
        if speculative:
            temperature = 0.0
            top_p = 1.0

        prompt = self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )
        inputs = self.tokenizer(
            prompt,
            return_tensors="pt",
            add_special_tokens=False,
        )
        input_ids = inputs["input_ids"].to(self.device)

        with self._generate_lock:
            if speculative:
                yield from self._generate_speculative(
                    input_ids=input_ids,
                    max_new_tokens=max_new_tokens,
                    draft_tokens=draft_tokens,
                )
            elif use_cache:
                yield from self._generate_cached(
                    input_ids=input_ids,
                    max_new_tokens=max_new_tokens,
                    temperature=temperature,
                    top_p=top_p,
                )
            else:
                yield from self._generate_no_cache(
                    input_ids=input_ids,
                    max_new_tokens=max_new_tokens,
                    temperature=temperature,
                    top_p=top_p,
                )

    # ------------------------------------------------------------------
    # No-cache generation
    # ------------------------------------------------------------------

    def _generate_no_cache(
        self,
        input_ids: torch.Tensor,
        max_new_tokens: int,
        temperature: float,
        top_p: float,
    ) -> Iterator[dict]:
        prompt_tokens = int(input_ids.shape[1])
        metrics = GenerationMetrics(mode="no_cache", prompt_tokens=prompt_tokens)
        current = input_ids
        started = time.perf_counter()

        for step in range(max_new_tokens):
            step_start = time.perf_counter()
            with torch.no_grad():
                output = self.model(current, use_cache=False)
            step_ms = (time.perf_counter() - step_start) * 1000.0

            logits = output.logits[:, -1, :].float()
            next_id = self._sample(logits, temperature=temperature, top_p=top_p)
            if next_id == self.tokenizer.eos_token_id:
                metrics.finish_reason = "eos"
                break

            text = self._decode_token(next_id)
            next_tensor = torch.tensor(
                [[next_id]], dtype=current.dtype, device=current.device
            )
            current = torch.cat([current, next_tensor], dim=1)
            metrics.generated_tokens += 1

            if step == 0:
                metrics.prefill_ms = step_ms
                metrics.ttft_ms = (time.perf_counter() - started) * 1000.0
                source = "prefill"
            else:
                metrics.decode_times_ms.append(step_ms)
                source = "decode"

            yield {
                "type": "token",
                "text": text,
                "token_id": int(next_id),
                "step": step,
                "source": source,
                "latency_ms": step_ms,
            }

        metrics.total_ms = (time.perf_counter() - started) * 1000.0
        if metrics.generated_tokens >= max_new_tokens:
            metrics.finish_reason = "length"
        metrics.kv_cache_bytes = 0
        metrics.kv_cache_tokens = 0
        metrics.kv_cache_layers = 0
        yield {"type": "final", "metrics": metrics.to_dict()}

    # ------------------------------------------------------------------
    # Cached generation
    # ------------------------------------------------------------------

    def _generate_cached(
        self,
        input_ids: torch.Tensor,
        max_new_tokens: int,
        temperature: float,
        top_p: float,
    ) -> Iterator[dict]:
        prompt_tokens = int(input_ids.shape[1])
        metrics = GenerationMetrics(mode="cache", prompt_tokens=prompt_tokens)
        started = time.perf_counter()

        prefill_start = time.perf_counter()
        with torch.no_grad():
            output = self.model(input_ids, use_cache=True)
        metrics.prefill_ms = (time.perf_counter() - prefill_start) * 1000.0

        past = output.past_key_values
        logits = output.logits[:, -1, :].float()
        next_id = self._sample(logits, temperature=temperature, top_p=top_p)

        if next_id == self.tokenizer.eos_token_id:
            metrics.ttft_ms = (time.perf_counter() - started) * 1000.0
            metrics.total_ms = (time.perf_counter() - started) * 1000.0
            metrics.finish_reason = "eos"
            self._attach_cache(metrics, past)
            yield {"type": "final", "metrics": metrics.to_dict()}
            return

        text = self._decode_token(next_id)
        metrics.ttft_ms = (time.perf_counter() - started) * 1000.0
        metrics.generated_tokens = 1
        yield {
            "type": "token",
            "text": text,
            "token_id": int(next_id),
            "step": 0,
            "source": "prefill",
            "latency_ms": metrics.prefill_ms,
        }

        for step in range(1, max_new_tokens):
            step_start = time.perf_counter()
            next_tensor = torch.tensor(
                [[next_id]], dtype=input_ids.dtype, device=input_ids.device
            )
            with torch.no_grad():
                output = self.model(
                    next_tensor,
                    past_key_values=past,
                    use_cache=True,
                )
            step_ms = (time.perf_counter() - step_start) * 1000.0

            past = output.past_key_values
            logits = output.logits[:, -1, :].float()
            next_id = self._sample(logits, temperature=temperature, top_p=top_p)
            if next_id == self.tokenizer.eos_token_id:
                metrics.finish_reason = "eos"
                break

            metrics.decode_times_ms.append(step_ms)
            metrics.generated_tokens += 1
            yield {
                "type": "token",
                "text": self._decode_token(next_id),
                "token_id": int(next_id),
                "step": step,
                "source": "decode",
                "latency_ms": step_ms,
            }

        metrics.total_ms = (time.perf_counter() - started) * 1000.0
        if metrics.generated_tokens >= max_new_tokens:
            metrics.finish_reason = "length"
        self._attach_cache(metrics, past)
        yield {"type": "final", "metrics": metrics.to_dict()}

    # ------------------------------------------------------------------
    # Speculative generation
    # ------------------------------------------------------------------

    def _generate_speculative(
        self,
        input_ids: torch.Tensor,
        max_new_tokens: int,
        draft_tokens: int,
    ) -> Iterator[dict]:
        if self.draft_model is None:
            raise RuntimeError("Draft model is not loaded")

        prompt_tokens = int(input_ids.shape[1])
        metrics = GenerationMetrics(mode="speculative", prompt_tokens=prompt_tokens)
        generated_ids: list[int] = []
        started = time.perf_counter()

        prefill_start = time.perf_counter()
        with torch.no_grad():
            output = self.model(input_ids, use_cache=True)
        metrics.prefill_ms = (time.perf_counter() - prefill_start) * 1000.0

        past = output.past_key_values
        next_logits = output.logits[:, -1, :].float()

        while len(generated_ids) < max_new_tokens:
            remaining = max_new_tokens - len(generated_ids)
            if remaining <= 1:
                next_id = int(torch.argmax(next_logits, dim=-1).item())
                if next_id == self.tokenizer.eos_token_id:
                    metrics.finish_reason = "eos"
                    break
                generated_ids.append(next_id)
                metrics.generated_tokens += 1
                if metrics.ttft_ms == 0.0:
                    metrics.ttft_ms = (
                        time.perf_counter() - started
                    ) * 1000.0
                yield {
                    "type": "token",
                    "text": self._decode_token(next_id),
                    "token_id": next_id,
                    "step": len(generated_ids) - 1,
                    "source": "target",
                    "latency_ms": 0.0,
                }
                break

            k = min(draft_tokens, remaining - 1)
            step_start = time.perf_counter()

            # The draft model is tiny. Re-prefilling the current sequence is
            # simpler than maintaining a second cache and rolling it back.
            if generated_ids:
                generated_tensor = torch.tensor(
                    [generated_ids], dtype=torch.long, device=self.device
                )
                draft_input = torch.cat([input_ids, generated_tensor], dim=1)
            else:
                draft_input = input_ids

            draft_start = time.perf_counter()
            with torch.no_grad():
                draft_output = self.draft_model.generate(
                    draft_input,
                    max_new_tokens=k,
                    do_sample=False,
                    num_beams=1,
                    use_cache=True,
                    pad_token_id=self.tokenizer.pad_token_id
                    or self.tokenizer.eos_token_id,
                )
            draft_ms = (time.perf_counter() - draft_start) * 1000.0
            draft_list = draft_output[0, draft_input.shape[1] :].tolist()

            if not draft_list:
                # Fallback to a normal decode step if the draft stops early.
                next_id = int(torch.argmax(next_logits, dim=-1).item())
                if next_id == self.tokenizer.eos_token_id:
                    metrics.finish_reason = "eos"
                    break
                generated_ids.append(next_id)
                metrics.generated_tokens += 1
                if metrics.ttft_ms == 0.0:
                    metrics.ttft_ms = (
                        time.perf_counter() - started
                    ) * 1000.0
                yield {
                    "type": "token",
                    "text": self._decode_token(next_id),
                    "token_id": next_id,
                    "step": len(generated_ids) - 1,
                    "source": "target",
                    "latency_ms": draft_ms,
                }
                next_tensor = torch.tensor(
                    [[next_id]], dtype=torch.long, device=self.device
                )
                with torch.no_grad():
                    output = self.model(
                        next_tensor,
                        past_key_values=past,
                        use_cache=True,
                    )
                past = output.past_key_values
                next_logits = output.logits[:, -1, :].float()
                metrics.decode_times_ms.append(
                    (time.perf_counter() - step_start) * 1000.0
                )
                continue

            metrics.draft_tokens += len(draft_list)

            # Verify all draft tokens in one target forward pass.
            draft_tensor = torch.tensor(
                [draft_list], dtype=torch.long, device=self.device
            )
            verify_start = time.perf_counter()
            with torch.no_grad():
                verify_output = self.model(
                    draft_tensor,
                    past_key_values=past,
                    use_cache=True,
                )
            verify_ms = (time.perf_counter() - verify_start) * 1000.0
            metrics.verification_steps += 1
            verify_logits = verify_output.logits.float()

            accepted = 0
            correction: int | None = None
            logits_for_next = next_logits

            for index, draft_id in enumerate(draft_list):
                predicted = int(torch.argmax(logits_for_next, dim=-1).item())
                if predicted == draft_id:
                    accepted += 1
                    logits_for_next = verify_logits[:, index, :]
                else:
                    correction = predicted
                    break

            metrics.accepted_tokens += accepted

            if accepted == len(draft_list):
                # All draft tokens matched. The target also reveals one bonus
                # token from the logits after the last accepted draft token.
                bonus = int(torch.argmax(logits_for_next, dim=-1).item())
                accepted_ids = draft_list + [bonus]
                sources = ["draft"] * len(draft_list) + ["target"]
                if bonus != self.tokenizer.eos_token_id:
                    bonus_tensor = torch.tensor(
                        [[bonus]], dtype=torch.long, device=self.device
                    )
                    with torch.no_grad():
                        bonus_output = self.model(
                            bonus_tensor,
                            past_key_values=past,
                            use_cache=True,
                        )
                    past = bonus_output.past_key_values
                    next_logits = bonus_output.logits[:, -1, :].float()
                else:
                    next_logits = logits_for_next
            else:
                # Keep the matching prefix, replace the first mismatch with the
                # target's correction, and drop the rest of the draft.
                accepted_ids = draft_list[:accepted] + [correction]
                sources = ["draft"] * accepted + ["correction"]
                # Transformers 5.x uses a negative delta: drop the rejected
                # draft tokens while keeping the accepted prefix.
                past.crop(-(len(draft_list) - accepted))
                correction_tensor = torch.tensor(
                    [[correction]], dtype=torch.long, device=self.device
                )
                with torch.no_grad():
                    correction_output = self.model(
                        correction_tensor,
                        past_key_values=past,
                        use_cache=True,
                    )
                past = correction_output.past_key_values
                next_logits = correction_output.logits[:, -1, :].float()

            metrics.decode_times_ms.append(
                (time.perf_counter() - step_start) * 1000.0
            )

            yield {
                "type": "draft",
                "proposed": [self._decode_token(t) for t in draft_list],
                "accepted": accepted,
                "rejected": len(draft_list) - accepted,
                "correction": (
                    self._decode_token(correction)
                    if correction is not None
                    else None
                ),
                "bonus": (
                    self._decode_token(bonus)
                    if accepted == len(draft_list)
                    else None
                ),
                "draft_ms": draft_ms,
                "verify_ms": verify_ms,
            }

            stop = False
            for token_id, source in zip(accepted_ids, sources):
                if token_id == self.tokenizer.eos_token_id:
                    metrics.finish_reason = "eos"
                    stop = True
                    break
                if len(generated_ids) >= max_new_tokens:
                    metrics.finish_reason = "length"
                    stop = True
                    break
                generated_ids.append(token_id)
                metrics.generated_tokens += 1
                if metrics.ttft_ms == 0.0:
                    metrics.ttft_ms = (
                        time.perf_counter() - started
                    ) * 1000.0
                yield {
                    "type": "token",
                    "text": self._decode_token(token_id),
                    "token_id": int(token_id),
                    "step": len(generated_ids) - 1,
                    "source": source,
                    "latency_ms": draft_ms + verify_ms,
                }
                if len(generated_ids) >= max_new_tokens:
                    metrics.finish_reason = "length"
                    stop = True
                    break

            if stop:
                break

        metrics.total_ms = (time.perf_counter() - started) * 1000.0
        if metrics.finish_reason == "stop" and (
            metrics.generated_tokens >= max_new_tokens
        ):
            metrics.finish_reason = "length"
        self._attach_cache(metrics, past)
        yield {"type": "final", "metrics": metrics.to_dict()}

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _decode_token(self, token_id: int) -> str:
        return self.tokenizer.decode([int(token_id)], skip_special_tokens=True)

    def _sample(
        self,
        logits: torch.Tensor,
        temperature: float,
        top_p: float,
    ) -> int:
        if temperature <= 1e-6:
            return int(torch.argmax(logits, dim=-1).item())

        logits = logits.float() / temperature
        if top_p < 1.0:
            sorted_logits, sorted_indices = torch.sort(
                logits, descending=True, dim=-1
            )
            probabilities = torch.softmax(sorted_logits, dim=-1)
            cumulative = torch.cumsum(probabilities, dim=-1)
            remove = cumulative > top_p
            remove[..., 1:] = remove[..., :-1].clone()
            remove[..., 0] = False
            sorted_logits = sorted_logits.masked_fill(
                remove, float("-inf")
            )
            logits = torch.full_like(
                logits, float("-inf")
            ).scatter_(-1, sorted_indices, sorted_logits)

        probabilities = torch.softmax(logits, dim=-1)
        return int(torch.multinomial(probabilities, num_samples=1).item())

    @staticmethod
    def _attach_cache(
        metrics: GenerationMetrics,
        cache: object,
    ) -> None:
        stats = CacheStats.from_cache(cache)
        metrics.kv_cache_bytes = stats.bytes
        metrics.kv_cache_tokens = stats.tokens
        metrics.kv_cache_layers = stats.layers

    # ------------------------------------------------------------------
    # Benchmark
    # ------------------------------------------------------------------

    def benchmark(
        self,
        messages: list[dict],
        max_new_tokens: int = 16,
        compare: str = "cache",
    ) -> list[dict]:
        """Run two short generations and return their final metrics."""

        if compare == "cache":
            runs = [
                ("cache", {"use_cache": True, "speculative": False}),
                ("no_cache", {"use_cache": False, "speculative": False}),
            ]
        elif compare == "speculative":
            runs = [
                ("baseline", {"use_cache": True, "speculative": False}),
                (
                    "speculative",
                    {
                        "use_cache": True,
                        "speculative": True,
                        "draft_tokens": 3,
                    },
                ),
            ]
        else:
            raise ValueError("compare must be 'cache' or 'speculative'")

        results = []
        for name, kwargs in runs:
            final = None
            for event in self.generate_chat(
                messages=messages,
                max_new_tokens=max_new_tokens,
                temperature=0.0,
                top_p=1.0,
                **kwargs,
            ):
                if event.get("type") == "final":
                    final = event["metrics"]
            results.append({"name": name, "metrics": final})
        return results
