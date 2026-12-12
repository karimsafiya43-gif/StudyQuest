# StudyQuest

StudyQuest is a lightweight Streamlit learning app with a PDF tutor. Upload a
text-based PDF to get key topics explained in simple English, take topic quizzes,
and request a clearer explanation when a concept needs review.

## Run locally on Windows

Create a Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey).
Create `.streamlit\secrets.toml` in the workspace root with:

```toml
STUDYQUEST_AI_PROVIDER = "gemini"
GEMINI_API_KEY = "your-new-api-key"
GEMINI_MODEL = "gemini-3.5-flash-lite"
SUPABASE_URL = "https://your-project.supabase.co"
SUPABASE_ANON_KEY = "your-project-anon-or-publishable-key"
```

This local secrets file is ignored by Git. From the StudyQuest workspace root,
install requirements and run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\StudyQuest-main\requirements.txt
.\.venv\Scripts\python.exe -m streamlit run .\StudyQuest-main\app.py
```

Gemini is the default provider and the default model is
`gemini-3.5-flash-lite`. The app uses only Streamlit and pypdf as Python
dependencies; AI requests use Python's standard-library HTTP client.

To use local Ollama instead, install [Ollama for Windows](https://ollama.com/download/windows),
run `ollama pull qwen2.5:3b`, and set `$env:STUDYQUEST_AI_PROVIDER = "ollama"`
before starting Streamlit.

## Deploy on Render

The root `render.yaml` deploys the Streamlit app on Render's free web-service
plan and selects Gemini, so no model needs to be installed on Render.

1. Create a Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey).
2. Create a Supabase project. In its SQL Editor, run
   [`supabase/schema.sql`](supabase/schema.sql).
   Email/password sign-in must be enabled in Supabase Authentication.
3. Connect this repository to Render and deploy its Blueprint.
4. Add `GEMINI_API_KEY`, `SUPABASE_URL`, and `SUPABASE_ANON_KEY` in Render's
   environment settings. Do not use or expose a Supabase `service_role` key.

The Supabase schema creates a private PDF bucket and row-level access policies.
Each signed-in user can access only their own uploaded PDFs, lessons, and quiz
or revision answers. It also enables private profiles and the pseudonymous global
XP leaderboard. Rerun the schema in Supabase after updating it. Supabase
free-tier storage and database limits apply.
With Supabase configured, learners can create an email/password account and
return to their saved PDFs, lessons, answers, and progress. Guest access is
disabled; without Supabase, StudyQuest displays a setup screen.

The default model, `gemini-3.5-flash-lite`, has a 1,048,576-token input context
and is optimized for low latency and document processing.
Gemini's free tier has quotas, which can run out or change. Google may use
free-tier prompts and responses to improve its services, and human reviewers
may process them. Do not upload sensitive or confidential PDFs. Gemini mode is
for adults 18+ only.

The app also supports Cloudflare Workers AI as an alternative by setting
`STUDYQUEST_AI_PROVIDER=cloudflare` and configuring `CLOUDFLARE_ACCOUNT_ID` and
`CLOUDFLARE_API_TOKEN`. Its free daily allowance is limited. Set
`GEMINI_MODEL` to change the Gemini model, or use `OLLAMA_HOST` and
`OLLAMA_MODEL` with the Ollama provider.

The app uses only Streamlit and pypdf as Python dependencies; all AI provider
requests use Python's standard-library HTTP client.

## Library and revision notes

- PDFs are limited to 20 MB, 1,000 pages, and 1,000,000 characters of selectable text.
- Long PDFs are summarized in chunks and may take longer.
- The Study Library stores uploaded PDFs privately in Supabase. Use only material
  you have the right to upload; library files are not shared with other users.
- The Study Notebook opens saved PDFs in an in-app reader and stores private
  notes and color-coded brush highlights alongside each document. Choose a
  marker color and draw directly on the page; marks are saved with the PDF. Run the latest
  `supabase/schema.sql` to add notebook storage to an existing project.
- Lessons classify PDFs into a subject; you can adjust the subject in the
  Library. The Quest Board lets you choose a subject and launch a Discovery,
  Quick Challenge, or Revision Rescue.
- Completed quizzes include revision practice for missed questions. Quiz answers,
  generated explanations, and revision attempts are saved with the PDF so you
  can continue later; first-attempt scores remain unchanged.
- Correct first-attempt answers earn 10 XP, and corrected revision answers earn
  15 XP. Correct answers in a fresh Quick Challenge also earn 10 XP once per
  question. Every 100 XP advances an Explorer level, with a celebration shown
  on the Quest Board when you reach the next level.
- Scanned PDFs without selectable text are not supported yet.
- PDF text is still sent to the configured AI provider when you build a lesson.
  Review that provider's data practices and avoid uploading sensitive documents.
- Supabase must be configured before learners can sign in or use the library.
