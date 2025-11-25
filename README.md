Human Content AI — dataset and training helpers

Files added:
- data/sample_train.jsonl — tiny sample training data
- data/sample_valid.jsonl — tiny sample validation data
- scripts/preprocess.py — creates processed JSONL and roots index (stem-based)
- scripts/train_t5.py — minimal Hugging Face Trainer script to fine-tune a seq2seq model (default t5-small)
- requirements.txt — python packages required

Quick start
1. Create a venv and install:

   python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt

2. Preprocess data:

   python scripts\preprocess.py

   This will create `data/processed_train.jsonl`, `data/processed_valid.jsonl`, and `data/roots_index.json`.

4. Generate per-root files (one JSON per root):

   python scripts\generate_roots_pages.py

   This writes `data/roots/index.json` and many files under `data/roots/<root>.json` with example occurrences and counts.

3. Train (small test run):

   set MODEL_CHECKPOINT=t5-small; set OUTPUT_DIR=./models/t5-finetuned; python scripts\train_t5.py

Notes and next steps
- This is a minimal starter. For real training you'll need much more training data and GPU acceleration.
- Consider using Hugging Face datasets in JSONL format with larger diverse samples for both AI-generated and humanized pairs.
- For root/lemma extraction, integrate `spacy` with language models for better lemmatization instead of PorterStemmer.
- To produce robust models, add evaluation metrics (BLEU/ROUGE/BERTScore) and checkpoints.
