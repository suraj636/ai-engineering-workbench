# CommentPolarityAnalyzer
This project builds a tool that reads comments and determines if they’re mean. It learns from many examples, practices, and then guesses if new comments are mean. After testing, it’s turned into a website where users can input comments and get the program’s assessment

## Interface

The demo is a two-comment scanner styled as a lab notebook sheet: each specimen card holds a comment and a verdict panel with six label chips. The summary counts how many labels were flagged for that comment. The two specimens and the run button fit one phone screen. The UI is in `demo_ui.py`; the notebook's final cells build it around `score_comment`.

![Comment polarity scanner: two comments classified](screenshots/session.png)

*Screenshot: UI preview with sample predictions. The real demo needs the Jigsaw training data and the trained `toxicity.h5` model saved by the notebook's training cells (neither is in this snapshot) — run the notebook through the final cells after training to launch it for real.*

> The notebook's final cells import `demo_ui.py` from this folder. Run Jupyter from the project root, or upload `demo_ui.py` alongside the notebook if you use Colab.
