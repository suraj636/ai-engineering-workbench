"""Two-comment Gradio UI for the comment polarity notebook.

The notebook's ``score_comment`` returns lines like ``toxic: False``. This UI
runs it on two comments side by side and renders the labels as verdict chips.
"""

from __future__ import annotations

import gradio as gr

GRADIO_MAJOR = int(gr.__version__.split(".")[0])

THEME = gr.themes.Base(
    primary_hue="orange",
    secondary_hue="violet",
    neutral_hue="stone",
)

CSS = """

"""

HEADER = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Caveat:wght@500;600&family=Courier+Prime:wght@400;700&family=Newsreader:opsz,wght@6..72,400;6..72,500;6..72,600&display=swap');

:root {
  --desk: #d8d0bf;
  --paper: #fbf7ea;
  --paper-2: #f5efdf;
  --ink: #26313b;
  --ink-soft: #4d5a64;
  --muted: #7f898e;
  --rule: #dbe4ea;
  --red: #b8483d;
  --blue: #245f92;
  --green: #5d7a45;
  --manila: #efe2c2;
}

html, body, .gradio-container, gradio-app, .main, .wrap {
  font-family: "Newsreader", Georgia, serif !important;
}

body {
  background-color: var(--desk) !important;
  background-image:
    radial-gradient(rgba(70, 58, 40, 0.14) 1px, transparent 1px),
    linear-gradient(180deg, rgba(255, 255, 255, 0.26), transparent 45%) !important;
  background-size: 22px 22px, 100% 100% !important;
  color: var(--ink) !important;
}

.gradio-container {
  max-width: 1200px !important;
  margin: 20px auto 30px !important;
  padding: 24px 38px 20px 68px !important;
  background-color: var(--paper) !important;
  background-image:
    linear-gradient(90deg, transparent 0 52px, rgba(184, 72, 61, 0.32) 52px, rgba(184, 72, 61, 0.32) 53px, transparent 53px),
    repeating-linear-gradient(180deg, transparent 0 31px, rgba(70, 95, 120, 0.11) 31px 32px) !important;
  border: 1px solid #d5cab1 !important;
  box-shadow:
    0 24px 60px rgba(48, 42, 30, 0.24),
    0 1px 0 rgba(255, 255, 255, 0.7) inset !important;
}

footer, .built-with, .show-api { display: none !important; }

/* ---------- header ---------- */

.cp-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
  padding: 0 0 12px;
  border-bottom: 2px solid var(--ink);
}

.cp-brand { display: flex; align-items: flex-start; gap: 14px; }

.cp-mark {
  width: 48px;
  height: 48px;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  border: 1.5px solid var(--ink);
  border-radius: 50%;
  background: var(--manila);
  color: var(--ink);
  font-family: "Courier Prime", monospace;
  font-size: 13px;
  font-weight: 700;
  transform: rotate(-4deg);
}

.cp-kicker {
  display: block;
  margin-bottom: 2px;
  font-family: "Courier Prime", monospace;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 2.2px;
  text-transform: uppercase;
  color: var(--red);
}

.cp-brand strong {
  display: block;
  font-family: "Newsreader", Georgia, serif;
  font-size: 34px;
  font-weight: 600;
  line-height: 1;
  letter-spacing: -0.035em;
  color: var(--ink) !important;
}

.cp-brand em {
  display: block;
  margin-top: 4px;
  font-size: 14px;
  font-style: italic;
  color: var(--muted) !important;
}

.cp-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
  padding-top: 4px;
}

.cp-chip {
  padding: 3px 0;
  font-family: "Courier Prime", monospace;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 1.4px;
  text-transform: uppercase;
  color: var(--ink-soft);
  border-bottom: 1px solid var(--ink);
}

.cp-stamp {
  padding: 6px 9px;
  border: 1.5px solid var(--red);
  background: transparent;
  color: var(--red);
  font-family: "Courier Prime", monospace;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 1.2px;
  transform: rotate(2deg);
  white-space: nowrap;
}

.cp-objective {
  display: flex;
  align-items: baseline;
  gap: 12px;
  padding: 9px 0 2px;
  border-bottom: 1px dashed rgba(38, 49, 59, 0.35);
  margin-bottom: 16px;
}

.cp-objective .tag {
  flex: 0 0 auto;
  font-family: "Courier Prime", monospace;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 1.5px;
  text-transform: uppercase;
  color: var(--red);
}

.cp-objective p {
  flex: 1;
  margin: 0;
  font-size: 15px;
  font-style: italic;
  color: var(--ink-soft);
}

.cp-objective .rev {
  flex: 0 0 auto;
  font-family: "Caveat", cursive;
  font-size: 19px;
  color: var(--blue);
  transform: rotate(-2deg);
}

/* ---------- specimens ---------- */

.scan-grid { gap: 18px !important; }

.scan-card {
  position: relative;
  background: rgba(255, 253, 246, 0.7) !important;
  border: 1px solid rgba(38, 49, 59, 0.45) !important;
  border-radius: 2px !important;
  box-shadow: 3px 3px 0 rgba(38, 49, 59, 0.08) !important;
  padding: 14px 15px 13px !important;
}

.scan-card::before {
  content: "";
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 3px;
  background: var(--red);
  opacity: 0.7;
}

.scan-card .block, .scan-card .form {
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
  padding: 0 !important;
}

.scan-card label, .scan-card .label, .scan-card .label-wrap,
.scan-card h3, .gradio-container .label {
  color: var(--muted) !important;
  background: transparent !important;
}

.scan-head {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-bottom: 8px;
  padding-bottom: 7px;
  border-bottom: 1px dashed rgba(38, 49, 59, 0.35);
}

.scan-head .specimen {
  width: 23px;
  height: 23px;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  border: 1.5px solid var(--ink);
  border-radius: 50%;
  font-family: "Courier Prime", monospace;
  font-size: 11px;
  font-weight: 700;
}

.scan-head strong {
  flex: 1;
  font-family: "Courier Prime", monospace;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 1.6px;
  text-transform: uppercase;
  color: var(--ink);
}

.scan-head .sample-id {
  font-family: "Courier Prime", monospace;
  font-size: 9px;
  color: var(--muted);
}

.comment-box textarea {
  min-height: 92px !important;
  padding: 8px 10px !important;
  background: transparent !important;
  color: var(--blue) !important;
  border: none !important;
  border-bottom: 1.5px solid rgba(38, 49, 59, 0.28) !important;
  border-radius: 0 !important;
  font-family: "Newsreader", Georgia, serif !important;
  font-size: 17px !important;
  line-height: 1.55 !important;
  box-shadow: none !important;
}

.comment-box textarea:focus {
  background: rgba(255, 255, 255, 0.55) !important;
  border-bottom-color: var(--blue) !important;
  outline: none !important;
  box-shadow: 0 2px 0 rgba(36, 95, 146, 0.18) !important;
}

/* ---------- verdicts ---------- */

.verdict-box { margin-top: 11px !important; }

.verdict-empty {
  padding: 10px 12px;
  border: 1px dashed rgba(38, 49, 59, 0.35);
  color: var(--muted);
  font-family: "Courier Prime", monospace;
  font-size: 9.5px;
  line-height: 1.5;
  text-align: left;
}

.verdict-summary {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-bottom: 7px;
  font-family: "Courier Prime", monospace;
  font-size: 9px;
  color: var(--muted);
  text-transform: uppercase;
  letter-spacing: 1px;
}

.verdict-summary b {
  font-family: "Newsreader", Georgia, serif;
  font-size: 22px;
  font-weight: 600;
  color: var(--red);
  letter-spacing: -0.02em;
}

.verdict-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.verdict-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 6px;
  border: 1px solid var(--green);
  background: rgba(93, 122, 69, 0.08);
  color: var(--green);
  font-family: "Courier Prime", monospace;
  font-size: 9px;
  line-height: 1.3;
}

.verdict-chip:nth-child(3n) { transform: rotate(-1deg); }
.verdict-chip:nth-child(4n) { transform: rotate(1deg); }

.verdict-chip b { font-weight: 700; }

.verdict-chip em {
  font-style: normal;
  text-transform: uppercase;
  font-size: 7px;
  letter-spacing: 0.8px;
  padding: 1px 3px;
  background: rgba(93, 122, 69, 0.16);
}

.verdict-chip.on {
  border-color: var(--red);
  background: rgba(184, 72, 61, 0.08);
  color: var(--red);
}

.verdict-chip.on em {
  background: rgba(184, 72, 61, 0.16);
  color: var(--red);
}

/* ---------- run + footer ---------- */

.scan-btn {
  margin-top: 14px !important;
  background: var(--ink) !important;
  color: var(--paper) !important;
  border: 1.5px solid var(--ink) !important;
  border-radius: 2px !important;
  box-shadow: 3px 3px 0 rgba(38, 49, 59, 0.25) !important;
  font-family: "Courier Prime", monospace !important;
  font-weight: 700 !important;
  font-size: 11px !important;
  letter-spacing: 1.4px !important;
  text-transform: uppercase !important;
  padding: 12px 16px !important;
}

.scan-btn:hover {
  background: var(--red) !important;
  border-color: var(--red) !important;
}

.cp-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 14px;
  padding-top: 9px;
  border-top: 1px solid rgba(38, 49, 59, 0.35);
  font-family: "Courier Prime", monospace;
  font-size: 9px;
  color: var(--muted) !important;
  flex-wrap: wrap;
}

.cp-footer span { color: var(--muted) !important; }
.cp-footer b { color: var(--ink) !important; }

button:focus-visible,
textarea:focus-visible,
input:focus-visible {
  outline: 2px solid var(--blue) !important;
  outline-offset: 2px !important;
}

/* Gradio's dark theme sets .prose to light text; keep the notebook legible. */
.gradio-container, .prose { color: var(--ink) !important; }
.cp-kicker, .cp-stamp, .cp-objective .tag, .verdict-summary b { color: var(--red) !important; }
.cp-brand em, .cp-objective p, .cp-chip, .cp-footer, .verdict-empty,
.verdict-summary, .scan-head .sample-id { color: var(--ink-soft) !important; }
.cp-objective .rev { color: var(--blue) !important; }
.scan-head strong, .scan-head .specimen, .cp-mark { color: var(--ink) !important; }
.verdict-chip.off { color: var(--green) !important; }
.verdict-chip.on { color: var(--red) !important; }
.verdict-chip b { color: inherit !important; }
.cp-footer b { color: var(--ink) !important; }

@media (max-width: 820px) {
  body { background: var(--paper) !important; }
  .gradio-container {
    width: 100% !important;
    max-width: 100% !important;
    margin: 0 !important;
    padding: 10px 10px 0 22px !important;
    border: none !important;
    box-shadow: none !important;
    background-image:
      linear-gradient(90deg, transparent 0 12px, rgba(184, 72, 61, 0.3) 12px, rgba(184, 72, 61, 0.3) 13px, transparent 13px),
      repeating-linear-gradient(180deg, transparent 0 31px, rgba(70, 95, 120, 0.09) 31px 32px) !important;
  }
  .cp-header {
    align-items: flex-start;
    gap: 10px;
    padding-bottom: 5px;
  }
  .cp-mark { width: 38px; height: 38px; font-size: 11px; }
  .cp-kicker { font-size: 7px; letter-spacing: 1.4px; }
  .cp-brand strong { font-size: 27px; }
  .cp-brand em { display: none; }
  .cp-meta { display: none !important; }
  .cp-chip { font-size: 7px; }
  .cp-stamp { font-size: 7px; padding: 5px 7px; }
  .cp-objective { display: none; }
  .scan-grid {
    flex-direction: column !important;
    gap: 5px !important;
  }
  .scan-card {
    width: 100% !important;
    padding: 9px 10px 8px !important;
    box-shadow: 2px 2px 0 rgba(38, 49, 59, 0.08) !important;
  }
  .scan-head { margin-bottom: 4px; padding-bottom: 4px; }
  .comment-box textarea { min-height: 48px !important; font-size: 16px !important; line-height: 1.35 !important; }
  .verdict-box { margin-top: 5px !important; }
  .verdict-empty { padding: 8px 9px; font-size: 8.5px; }
  .verdict-summary { margin-bottom: 5px; font-size: 8px; }
  .verdict-summary b { font-size: 18px; }
  .verdict-chip { font-size: 8px; padding: 2px 5px; }
  .scan-btn { margin-top: 6px !important; padding: 9px 12px !important; font-size: 10px !important; }
  .cp-footer { display: none !important; }
}

@media (max-width: 420px) {
  .cp-brand strong { font-size: 23px; }

}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }
}
</style>
<div class="cp-header">
  <div class="cp-brand">
    <div class="cp-mark">04</div>
    <div>
      <span class="cp-kicker">NLP lab notebook · entry 04</span>
      <strong>Comment Polarity</strong>
      <em>two comments · six toxicity labels · one verdict sheet</em>
    </div>
  </div>
  <div class="cp-meta">
    <span class="cp-chip">Jigsaw</span>
    <span class="cp-chip">BiLSTM</span>
    <span class="cp-stamp">EXPERIMENT 04</span>
  </div>
</div>
<div class="cp-objective">
  <span class="tag">Objective</span>
  <p>Run two comments through the notebook's classifier and read the six labels side by side.</p>
  <span class="rev">rev. 04</span>
</div>
"""

FOOTER = """
<div class="cp-footer">
  <span><b>Model</b> toxicity.h5 &nbsp;/&nbsp; <b>Labels</b> toxic, severe_toxic, obscene, threat, insult, identity_hate</span>
  <span>Trained on Jigsaw / threshold 0.50</span>
</div>
"""


def _verdict_html(raw: str) -> str:
    chips = []
    flagged = 0
    total = 0
    for line in (raw or "").splitlines():
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        name = name.strip()
        if not name:
            continue
        total += 1
        is_on = value.strip().lower() == "true"
        if is_on:
            flagged += 1
        cls = "on" if is_on else "off"
        label = "flagged" if is_on else "clean"
        chips.append(
            f'<span class="verdict-chip {cls}"><b>{name}</b><em>{label}</em></span>'
        )
    if not chips:
        return f'<div class="verdict-empty">{raw or "No verdict returned."}</div>'
    return (
        f'<div class="verdict-summary"><b>{flagged}</b> of {total} labels flagged</div>'
        f'<div class="verdict-chips">{"".join(chips)}</div>'
    )


def build_demo(score_fn):
    def classify(comment_a, comment_b):
        return _verdict_html(score_fn(comment_a)), _verdict_html(score_fn(comment_b))

    blocks_kwargs = {"title": "Comment Polarity"}
    if GRADIO_MAJOR < 6:
        blocks_kwargs.update(theme=THEME, css=CSS)

    with gr.Blocks(**blocks_kwargs) as demo:
        gr.HTML(HEADER)

        with gr.Row(elem_classes=["scan-grid"]):
            with gr.Column(elem_classes=["scan-card"]):
                gr.HTML(
                    '<div class="scan-head"><span class="specimen">A</span>'
                    '<strong>Specimen A</strong><span class="sample-id">comment 01</span></div>'
                )
                text_a = gr.Textbox(
                    label="",
                    show_label=False,
                    lines=2,
                    value="I love this update — the new dashboard is fast and clear.",
                    elem_classes=["comment-box"],
                )
                out_a = gr.HTML(
                    '<div class="verdict-empty">Run the scanner to classify this comment.</div>',
                    elem_classes=["verdict-box"],
                )

            with gr.Column(elem_classes=["scan-card"]):
                gr.HTML(
                    '<div class="scan-head"><span class="specimen">B</span>'
                    '<strong>Specimen B</strong><span class="sample-id">comment 02</span></div>'
                )
                text_b = gr.Textbox(
                    label="",
                    show_label=False,
                    lines=2,
                    value="You are an idiot and I will make you regret this.",
                    elem_classes=["comment-box"],
                )
                out_b = gr.HTML(
                    '<div class="verdict-empty">Run the scanner to classify this comment.</div>',
                    elem_classes=["verdict-box"],
                )

        classify_btn = gr.Button(
            "Run classifier >",
            variant="primary",
            elem_classes=["scan-btn"],
        )
        classify_btn.click(
            classify,
            inputs=[text_a, text_b],
            outputs=[out_a, out_b],
        )

        gr.HTML(FOOTER)

    return demo


def launch_demo_ui(demo, **kwargs):
    if GRADIO_MAJOR >= 6:
        kwargs.setdefault("theme", THEME)
        kwargs.setdefault("css", CSS)
    demo.launch(**kwargs)
