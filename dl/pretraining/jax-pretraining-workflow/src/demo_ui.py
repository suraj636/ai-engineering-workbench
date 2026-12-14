"""Shared Gradio UI for the MiniGPT story demo.

Keeping the layout here means the real demo and the screenshot harness render
the same interface. Only ``generate_fn`` differs.
"""

from __future__ import annotations

import gradio as gr

GRADIO_MAJOR = int(gr.__version__.split(".")[0])

THEME = gr.themes.Base(
    primary_hue="green",
    secondary_hue="amber",
    neutral_hue="stone",
)

CSS = """
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Press+Start+2P&family=VT323&display=swap');

:root {
  --bg: #080b08;
  --bg-2: #0d120c;
  --panel: #10160f;
  --panel-2: #141c12;
  --line: #35452c;
  --line-hot: #6f8f56;
  --phosphor: #b9ff72;
  --phosphor-dim: #7fb34f;
  --amber: #ffc44d;
  --cream: #ece7cf;
  --muted: #8d9a7f;
  --red: #ff6b5e;
}

body, .gradio-container, gradio-app, .main, .wrap {
  background-color: var(--bg) !important;
  background-image:
    radial-gradient(circle at 18% 0%, rgba(185, 255, 114, 0.07), transparent 38%),
    radial-gradient(circle at 88% 100%, rgba(255, 196, 77, 0.05), transparent 40%),
    linear-gradient(rgba(185, 255, 114, 0.035) 1px, transparent 1px),
    linear-gradient(90deg, rgba(185, 255, 114, 0.035) 1px, transparent 1px) !important;
  background-size: auto, auto, 36px 36px, 36px 36px !important;
  color: var(--cream) !important;
  font-family: "IBM Plex Mono", "Consolas", monospace !important;
}

body::after {
  content: "";
  position: fixed;
  inset: 0;
  z-index: 9999;
  pointer-events: none;
  background: repeating-linear-gradient(
    180deg,
    rgba(0, 0, 0, 0) 0,
    rgba(0, 0, 0, 0) 2px,
    rgba(0, 0, 0, 0.18) 3px,
    rgba(0, 0, 0, 0.18) 4px
  );
  opacity: 0.55;
}

.gradio-container { max-width: 1280px !important; margin: 0 auto !important; padding: 0 18px 18px !important; }
footer, .built-with, .show-api { display: none !important; }

/* ---------- header ---------- */

.mg-header {
  display: flex; align-items: center; justify-content: space-between; gap: 16px;
  padding: 18px 0 14px;
  border-bottom: 3px solid var(--line-hot);
}
.mg-brand { display: flex; align-items: center; gap: 14px; }
.mg-mark {
  width: 50px; height: 50px; display: grid; place-items: center;
  background: var(--phosphor); color: #0a1206;
  font-family: "Press Start 2P", monospace; font-weight: 400; font-size: 13px;
  border: 3px solid var(--cream);
  box-shadow: 4px 4px 0 #000, inset 0 0 0 2px #5f8d38;
  image-rendering: pixelated;
}
.mg-brand strong {
  display: block; font-family: "Press Start 2P", "Arial Black", sans-serif;
  font-size: 21px; line-height: 1.25; text-transform: uppercase;
  color: var(--phosphor) !important;
  text-shadow: 0 0 14px rgba(185, 255, 114, 0.45), 3px 3px 0 #0b1407;
  letter-spacing: 0.02em;
}
.mg-brand span {
  display: block; margin-top: 6px; font-family: "VT323", monospace;
  font-size: 17px; letter-spacing: 2px; text-transform: uppercase;
  color: var(--muted) !important;
}
.mg-meta { display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
.mg-chip {
  padding: 7px 10px; font-family: "IBM Plex Mono", monospace; font-size: 10px;
  font-weight: 600; border: 2px solid var(--line-hot); border-radius: 0;
  background: var(--panel); color: var(--phosphor-dim);
  letter-spacing: 0.08em; text-transform: uppercase;
}
.mg-stamp {
  padding: 7px 10px; font-family: "Press Start 2P", monospace; font-size: 8px;
  border: 2px solid var(--cream); border-radius: 0;
  background: var(--amber); color: #171006;
  box-shadow: 3px 3px 0 #000; white-space: nowrap; line-height: 1.4;
}

.mg-ticker {
  overflow: hidden; background: var(--panel-2); color: var(--phosphor-dim);
  border: 2px solid var(--line); border-top: none; padding: 6px 0;
  margin-bottom: 18px;
}
.mg-ticker div {
  display: flex; gap: 42px; width: max-content;
  font-family: "IBM Plex Mono", monospace; font-size: 10px; font-weight: 600;
  letter-spacing: 3px; white-space: nowrap; animation: mg-ticker 28s linear infinite;
}
.mg-ticker b { color: var(--amber); font-weight: 600; }
@keyframes mg-ticker { to { transform: translateX(-50%); } }

/* ---------- panels ---------- */

.brief-card .block, .output-card .block,
.brief-card .form, .output-card .form {
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
  padding: 0 !important;
}

.brief-card label, .brief-card .label-wrap,
.brief-card span[data-testid="block-label"],
.output-card label, .output-card .label-wrap,
.gradio-container label, .gradio-container .label-wrap,
.gradio-container h3, .gradio-container span[data-testid="block-label"] {
  color: var(--muted) !important;
  background: transparent !important;
}

.gradio-container input { color: var(--phosphor) !important; }
.gradio-container .label { color: var(--muted) !important; background: transparent !important; }

.controls-row { background: transparent !important; gap: 16px !important; }
.controls-row .block {
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
}
.controls-row label, .controls-row .label-wrap { color: var(--muted) !important; }
.controls-row input[type="number"] {
  background: var(--bg-2) !important;
  color: var(--phosphor) !important;
  border: 2px solid var(--line-hot) !important;
  border-radius: 0 !important;
  font-family: "VT323", monospace !important;
  font-size: 20px !important;
}

.brief-card, .output-card {
  background: var(--panel) !important;
  border: 3px solid var(--line-hot) !important;
  border-radius: 0 !important;
  box-shadow: 8px 8px 0 #000, inset 0 0 0 2px #060a05 !important;
  padding: 24px 20px 18px !important;
  position: relative !important;
}
.brief-card::before, .output-card::before {
  position: absolute; top: -13px; left: 14px;
  padding: 3px 7px; background: var(--bg); color: var(--amber);
  font-family: "Press Start 2P", monospace; font-size: 7px;
  letter-spacing: 0; line-height: 1.4;
}
.brief-card::before { content: "INPUT / 01"; }
.output-card::before { content: "OUTPUT / 02"; }

.brief-card label span, .brief-card .label-wrap span,
.output-card label span, .output-card .label-wrap span {
  font-family: "IBM Plex Mono", monospace !important;
  font-size: 10px !important; font-weight: 600 !important;
  letter-spacing: 1.6px !important; text-transform: uppercase !important;
  color: var(--phosphor-dim) !important;
}

textarea, input[type="text"], input[type="url"] {
  background: #070a06 !important;
  color: var(--phosphor) !important;
  border: 2px solid var(--line-hot) !important;
  border-radius: 0 !important;
  font-family: "VT323", "Consolas", monospace !important;
  font-size: 20px !important;
  line-height: 1.45 !important;
  box-shadow: inset 0 0 18px rgba(0, 0, 0, 0.65) !important;
  caret-color: var(--amber);
}
textarea:focus, input:focus {
  outline: none !important;
  border-color: var(--phosphor) !important;
  box-shadow: 0 0 0 2px rgba(185, 255, 114, 0.22), inset 0 0 18px rgba(0, 0, 0, 0.65) !important;
}

#story-prompt textarea { min-height: 108px !important; line-height: 1.4 !important; }
#story-output textarea {
  min-height: 240px !important;
  font-size: 21px !important;
  line-height: 1.4 !important;
  background: #060a05 !important;
  color: var(--phosphor) !important;
  text-shadow: 0 0 8px rgba(185, 255, 114, 0.32);
}

button:focus-visible,
textarea:focus-visible,
input:focus-visible {
  outline: 2px solid var(--amber) !important;
  outline-offset: 2px !important;
}

input[type="range"] { accent-color: var(--phosphor); }
.gradio-container .wrap input[type="range"] { accent-color: var(--phosphor) !important; }

.generate-btn {
  background: var(--amber) !important;
  color: #171006 !important;
  border: 3px solid var(--cream) !important;
  border-radius: 0 !important;
  box-shadow: 5px 5px 0 #000 !important;
  font-family: "Press Start 2P", monospace !important;
  font-size: 10px !important;
  line-height: 1.5 !important;
  letter-spacing: 0.02em !important;
  padding: 14px 16px !important;
  text-transform: uppercase;
  transition: transform .06s step-end, box-shadow .06s step-end, background .12s !important;
}
.generate-btn:hover {
  background: var(--phosphor) !important;
  color: #0a1206 !important;
  transform: translate(-1px, -1px) !important;
  box-shadow: 6px 6px 0 #000 !important;
}

.prompt-note {
  margin: 12px 0 0; font-family: "IBM Plex Mono", monospace;
  font-size: 10px; color: var(--muted); line-height: 1.6;
  border-left: 2px solid var(--line-hot); padding-left: 9px;
}
.output-head {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  margin-bottom: 10px; padding-bottom: 10px; border-bottom: 2px dashed var(--line-hot);
}
.output-head strong {
  font-family: "Press Start 2P", "Arial Black", sans-serif;
  font-size: 10px; text-transform: uppercase; color: var(--phosphor) !important;
  line-height: 1.5;
}
.output-pill {
  padding: 4px 8px; font-family: "IBM Plex Mono", monospace; font-size: 9px;
  font-weight: 600; letter-spacing: 1px; border: 2px solid var(--line-hot);
  border-radius: 0; background: var(--panel-2); color: var(--amber);
}
.mg-footer {
  display: none !important; align-items: center; justify-content: space-between; gap: 12px;
  margin-top: 20px; padding-top: 12px; border-top: 2px solid var(--line-hot);
  font-family: "IBM Plex Mono", monospace; font-size: 10px; color: var(--muted) !important;
  flex-wrap: wrap; letter-spacing: 0.03em;
}
.mg-footer span { color: var(--muted) !important; }
.mg-footer b { color: var(--phosphor) !important; font-weight: 600; }

.examples { margin-top: 6px !important; }
.prompt-examples {
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
  padding: 0 !important;
}
.examples h3, .examples label, .examples .label-wrap,
.examples span[data-testid="block-label"],
.prompt-examples label, .prompt-examples .label-wrap,
.prompt-examples h3, .prompt-examples span[data-testid="block-label"] {
  color: var(--muted) !important;
  background: transparent !important;
  opacity: 1 !important;
}
.examples table { border-collapse: collapse !important; width: 100% !important; }
.examples td {
  padding: 7px 8px !important; border: 1px solid var(--line) !important;
  font-family: "IBM Plex Mono", monospace !important; font-size: 10px !important;
  background: var(--bg-2) !important; color: var(--phosphor-dim) !important;
  cursor: pointer; line-height: 1.5;
}
.examples td:hover { background: var(--line) !important; color: var(--amber) !important; }

@media (max-width: 820px) {
  html, body { width: 100% !important; overflow-x: hidden !important; }
  .gradio-container {
    width: 100% !important; max-width: 100% !important;
    padding: 0 8px 2px !important;
  }
  .gradio-container .wrap,
  .gradio-container .row,
  .gradio-container .column { min-width: 0 !important; max-width: 100% !important; }
  .gradio-container .row:not(.controls-row) { flex-direction: column !important; gap: 12px !important; }
  .brief-card, .output-card {
    flex: 0 0 auto !important;
    width: 100% !important;
    padding: 14px 10px 8px !important;
    box-shadow: 5px 5px 0 #000 !important;
  }
  .brief-card .block, .output-card .block,
  .brief-card textarea, .output-card textarea { width: 100% !important; min-width: 0 !important; }
  .mg-header {
    flex-wrap: nowrap; gap: 8px; padding: 10px 0 8px;
  }
  .mg-brand { gap: 8px; min-width: 0; }
  .mg-mark {
    width: 34px; height: 34px; font-size: 9px;
    border-width: 2px; box-shadow: 3px 3px 0 #000;
  }
  .mg-brand strong { font-size: 13px; line-height: 1.3; }
  .mg-brand span { font-size: 13px; letter-spacing: 1px; margin-top: 3px; }
  .mg-meta { gap: 5px; flex-shrink: 0; }
  .mg-chip { display: none; }
  .mg-stamp { font-size: 7px; padding: 6px; box-shadow: 2px 2px 0 #000; }
  .mg-ticker { margin-bottom: 10px; padding: 4px 0; }
  .mg-ticker div { font-size: 8px; gap: 28px; }
  .brief-card::before, .output-card::before { font-size: 6px; top: -11px; }
  #story-prompt textarea { min-height: 74px !important; font-size: 18px !important; }
  #story-output textarea { min-height: 230px !important; font-size: 20px !important; }
  .controls-row { gap: 10px !important; }
  .generate-btn { font-size: 9px !important; padding: 12px !important; }
  .prompt-note, .examples, .mg-footer { display: none !important; }
  .output-head strong { font-size: 9px; }
}

@media (prefers-reduced-motion: reduce) {
  .mg-ticker div { animation: none !important; }
  * { transition-duration: 0.01ms !important; }
}
"""

HEADER = """
<style>
@media (max-width: 820px) {
  html, body { width: 100% !important; max-width: 100% !important; overflow-x: hidden !important; }
  .gradio-container {
    width: 100% !important;
    max-width: 100% !important;
    padding: 0 8px 10px !important;
  }
  .gradio-container .wrap,
  .gradio-container .row,
  .gradio-container .column {
    min-width: 0 !important;
    max-width: 100% !important;
  }
  .gradio-container .row:not(.controls-row) {
    flex-direction: column !important;
    gap: 10px !important;
  }
  .brief-card, .output-card {
    width: 100% !important;
    flex: 0 0 auto !important;
    padding: 14px 10px 8px !important;
    box-shadow: 5px 5px 0 #000 !important;
  }
  .brief-card textarea, .output-card textarea {
    width: 100% !important;
    min-width: 0 !important;
  }
  #story-prompt textarea { min-height: 74px !important; font-size: 18px !important; }
  #story-output textarea { min-height: 232px !important; font-size: 20px !important; }
  .mg-meta .mg-chip { display: none !important; }
  .mg-ticker { display: none !important; }
  .mg-header { padding: 4px 0 2px !important; }
  .mg-brand span { display: none !important; }
  .mg-mobile-switch { margin-bottom: 2px !important; }
  .output-head { margin-bottom: 4px !important; padding-bottom: 4px !important; }
  .prompt-note, .examples, .mg-footer { display: none !important; }
  .controls-row { gap: 10px !important; }
  .mg-viewports { display: block !important; }
  .mg-view-radio {
    position: absolute !important;
    width: 1px !important;
    height: 1px !important;
    opacity: 0 !important;
  }
  .mg-mobile-switch {
    display: flex !important;
    gap: 4px;
    margin: 0 0 8px;
    padding: 4px;
    border: 2px solid var(--line-hot);
    background: var(--panel);
  }
  .mg-mobile-switch label {
    flex: 1;
    padding: 8px 6px;
    text-align: center;
    font-family: "Press Start 2P", monospace;
    font-size: 7px;
    line-height: 1.5;
    color: var(--muted);
    border: 1px solid transparent;
    cursor: pointer;
  }
  #mg-view-input:checked ~ .mg-mobile-switch label[for="mg-view-input"],
  #mg-view-output:checked ~ .mg-mobile-switch label[for="mg-view-output"] {
    background: var(--phosphor);
    color: #0a1206;
  }
  #mg-view-input:focus-visible ~ .mg-mobile-switch label[for="mg-view-input"],
  #mg-view-output:focus-visible ~ .mg-mobile-switch label[for="mg-view-output"] {
    outline: 2px solid var(--amber);
    outline-offset: 2px;
  }
  body:has(#mg-view-output:checked) .brief-card { display: none !important; }
  body:has(#mg-view-input:checked) .output-card { display: none !important; }
  .controls-row input[type="number"] {
    appearance: textfield;
    -moz-appearance: textfield;
  }
  .controls-row input[type="number"]::-webkit-inner-spin-button,
  .controls-row input[type="number"]::-webkit-outer-spin-button {
    -webkit-appearance: none;
    margin: 0;
  }
}
@media (min-width: 821px) {
  .gradio-container { padding-bottom: 10px !important; }
  .mg-viewports { display: none !important; }
}
</style>
<div class="mg-viewports" role="group" aria-label="Console view">
  <input class="mg-view-radio" type="radio" name="mg-view" id="mg-view-input" checked>
  <input class="mg-view-radio" type="radio" name="mg-view" id="mg-view-output">
  <div class="mg-mobile-switch">
    <label for="mg-view-input">INPUT / 01</label>
    <label for="mg-view-output">STORY / 02</label>
  </div>
</div>
<div class="mg-header">
  <div class="mg-brand">
    <div class="mg-mark">MG</div>
    <div>
      <strong>MiniGPT</strong>
      <span>story console // trained from scratch</span>
    </div>
  </div>
  <div class="mg-meta">
    <span class="mg-chip">JAX / Flax NNX</span>
    <span class="mg-chip">~3.5M params</span>
    <span class="mg-stamp">INSERT PROMPT</span>
  </div>
</div>
<div class="mg-ticker" aria-hidden="true">
  <div>
    <span><b>* SYSTEM READY</b> // PROMPT &gt; SAMPLE &gt; STORY &gt; REPEAT // TINY STORIES // MAX 128 TOKENS //</span>
    <span><b>* SYSTEM READY</b> // PROMPT &gt; SAMPLE &gt; STORY &gt; REPEAT // TINY STORIES // MAX 128 TOKENS //</span>
    <span><b>* SYSTEM READY</b> // PROMPT &gt; SAMPLE &gt; STORY &gt; REPEAT // TINY STORIES // MAX 128 TOKENS //</span>
    <span><b>* SYSTEM READY</b> // PROMPT &gt; SAMPLE &gt; STORY &gt; REPEAT // TINY STORIES // MAX 128 TOKENS //</span>
  </div>
</div>
"""

FOOTER = """
<div class="mg-footer">
  <span><b>Checkpoint</b> ? small_checkpoint.orbax &nbsp;|&nbsp; <b>Tokenizer</b> ? custom BPE, 4096</span>
  <span>6 layers ? 6 heads ? 192 dim ? max 128 tokens</span>
</div>
"""


def build_demo(generate_fn):
    """Build the story-factory UI around a ``generate_fn``."""

    def run(prompt, temperature, max_tokens):
        prompt = (prompt or "").strip()
        if not prompt:
            return "Write a story prompt first — even one line is enough."
        return generate_fn(prompt, temperature, max_tokens)

    blocks_kwargs = {"title": "MiniGPT Story Generator", "fill_width": True}
    if GRADIO_MAJOR < 6:
        blocks_kwargs.update(theme=THEME, css=CSS)

    with gr.Blocks(**blocks_kwargs) as demo:
        gr.HTML(HEADER)

        with gr.Row(equal_height=False):
            with gr.Column(scale=5, elem_classes=["brief-card"]):
                prompt = gr.Textbox(
                    label="Story prompt",
                    placeholder="Once upon a time, a tiny robot found a lost star...",
                    lines=4,
                    elem_id="story-prompt",
                )
                with gr.Row(elem_classes=["controls-row"]):
                    temperature = gr.Slider(
                        minimum=0.1,
                        maximum=1.5,
                        value=0.8,
                        step=0.01,
                        label="Temperature",
                    )
                    max_tokens = gr.Slider(
                        minimum=1,
                        maximum=200,
                        value=80,
                        step=1,
                        label="Max tokens",
                    )
                generate = gr.Button(
                    "Run story >",
                    variant="primary",
                    elem_classes=["generate-btn"],
                )
                gr.HTML(
                    '<p class="prompt-note">The model continues your prompt. '
                    "Lower temperature is safer; higher is stranger.</p>"
                )
                with gr.Column(elem_classes=["prompt-examples"]):
                    gr.Examples(
                        examples=[
                            ["Once upon a time, a tiny robot found a lost star."],
                            ["The little fox wanted to paint the moon."],
                            ["On a rainy morning, the cat opened a bakery."],
                        ],
                        inputs=prompt,
                        label="Try a prompt",
                    )

            with gr.Column(scale=7, elem_classes=["output-card"]):
                gr.HTML(
                    '<div class="output-head"><strong>Story output</strong>'
                    '<span class="output-pill">SAMPLED</span></div>'
                )
                output = gr.Textbox(
                    label="",
                    show_label=False,
                    lines=18,
                    interactive=False,
                    placeholder="Your story appears here...",
                    elem_id="story-output",
                )

        generate.click(
            run,
            inputs=[prompt, temperature, max_tokens],
            outputs=output,
        )
        prompt.submit(
            run,
            inputs=[prompt, temperature, max_tokens],
            outputs=output,
        )

        gr.HTML(FOOTER)

    return demo


def launch_demo_ui(demo, **kwargs):
    """Launch with theme/CSS on Gradio 6, where they moved to launch()."""

    if GRADIO_MAJOR >= 6:
        kwargs.setdefault("theme", THEME)
        kwargs.setdefault("css", CSS)
    demo.launch(**kwargs)
