# StudyQuest

StudyQuest is a learning workspace with a little game-world sparkle. This first
version is a Streamlit prototype with sample content and navigation for Home,
Quest board, Study library, and Progress. It does not connect to an AI service
or persist data yet.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
streamlit run app.py
```

On Windows, activate the virtual environment with `.venv\Scripts\activate`.