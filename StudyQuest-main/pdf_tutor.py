"""Streamlit interface for the PDF tutor."""

from __future__ import annotations

import copy
import html
import os
import uuid
from typing import Any

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from study_engine import (
    DEFAULT_CLOUDFLARE_MODEL,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_GROQ_MODEL,
    DEFAULT_MODEL,
    DEFAULT_OLLAMA_HOST,
    DEFAULT_OPENROUTER_MODEL,
    GROQ_ENDPOINT,
    OPENROUTER_ENDPOINT,
    CloudflareWorkersAIClient,
    FallbackModelClient,
    GeminiClient,
    JSONModelClient,
    ModelServiceError,
    OllamaClient,
    OpenAICompatibleClient,
    StudyContentError,
    answer_pdf_question,
    extract_pdf_text,
    generate_concept_review,
    generate_quest_questions,
    generate_study_guide,
)
from study_resources import build_video_suggestions
from study_storage import SupabaseError, SupabaseStore


def _setting(name: str, default: str = "") -> str:
    environment_value = os.getenv(name, "").strip()
    if environment_value:
        return environment_value

    try:
        secret_value = st.secrets.get(name, default)
    except StreamlitSecretNotFoundError:
        return default
    return secret_value.strip() if isinstance(secret_value, str) else default


def _build_provider_client(
    provider: str,
    custom_key: str = "",
    custom_model: str = "",
    custom_host: str = "",
) -> tuple[JSONModelClient, str] | None:
    provider = provider.lower().strip()
    if provider == "gemini":
        api_key = custom_key or _setting("GEMINI_API_KEY")
        if not api_key:
            return None
        model = custom_model or _setting("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
        return GeminiClient(api_key, max_output_tokens=32_768), model or DEFAULT_GEMINI_MODEL
    if provider == "groq":
        api_key = custom_key or _setting("GROQ_API_KEY")
        if not api_key:
            return None
        model = custom_model or _setting("GROQ_MODEL", DEFAULT_GROQ_MODEL)
        return (
            OpenAICompatibleClient(GROQ_ENDPOINT, api_key, max_tokens=4_096),
            model or DEFAULT_GROQ_MODEL,
        )
    if provider == "openrouter":
        api_key = custom_key or _setting("OPENROUTER_API_KEY")
        if not api_key:
            return None
        model = custom_model or _setting("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL)
        return (
            OpenAICompatibleClient(
                OPENROUTER_ENDPOINT,
                api_key,
                max_tokens=4_096,
                extra_headers={"X-Title": "StudyQuest"},
            ),
            model or DEFAULT_OPENROUTER_MODEL,
        )
    if provider == "cloudflare":
        account_id = _setting("CLOUDFLARE_ACCOUNT_ID")
        api_token = custom_key or _setting("CLOUDFLARE_API_TOKEN")
        if not account_id or not api_token:
            return None
        model = custom_model or _setting("CLOUDFLARE_MODEL", DEFAULT_CLOUDFLARE_MODEL)
        return (
            CloudflareWorkersAIClient(account_id, api_token),
            model or DEFAULT_CLOUDFLARE_MODEL,
        )
    if provider == "ollama":
        model = custom_model or _setting("OLLAMA_MODEL", DEFAULT_MODEL)
        host = custom_host or _setting("OLLAMA_HOST", DEFAULT_OLLAMA_HOST)
        return (
            OllamaClient(host or DEFAULT_OLLAMA_HOST, num_predict=4_096),
            model or DEFAULT_MODEL,
        )
    return None


def _client_and_model() -> tuple[JSONModelClient, str]:
    custom_cfg = st.session_state.get("custom_ai_config")
    if isinstance(custom_cfg, dict):
        selected_provider = str(custom_cfg.get("provider", "auto")).lower()
        custom_key = str(custom_cfg.get("api_key", "")).strip()
        custom_model = str(custom_cfg.get("model", "")).strip()
        custom_host = str(custom_cfg.get("ollama_host", "")).strip()
    else:
        selected_provider = "auto"
        custom_key = ""
        custom_model = ""
        custom_host = ""

    default_provider = _setting("STUDYQUEST_AI_PROVIDER", "gemini").lower()

    if selected_provider != "auto":
        built = _build_provider_client(
            selected_provider,
            custom_key=custom_key,
            custom_model=custom_model,
            custom_host=custom_host,
        )
        if built is not None:
            return built
        raise ModelServiceError(
            f"The selected AI provider ({selected_provider}) needs an API key or server configured."
        )

    # Auto mode: prioritize custom key / default provider, then any configured fallbacks
    candidate_order: list[str] = []
    for name in (default_provider, "gemini", "groq", "openrouter", "cloudflare"):
        if name and name not in candidate_order:
            candidate_order.append(name)

    providers: list[tuple[JSONModelClient, str]] = []
    for idx, name in enumerate(candidate_order):
        built = _build_provider_client(
            name,
            custom_key=custom_key if idx == 0 else "",
            custom_model=custom_model if idx == 0 else "",
            custom_host=custom_host,
        )
        if built is not None:
            providers.append(built)

    if default_provider == "ollama" or _setting("OLLAMA_ENABLED", "").lower() in {"1", "true", "yes"}:
        ollama_built = _build_provider_client("ollama", custom_model=custom_model, custom_host=custom_host)
        if ollama_built is not None:
            providers.append(ollama_built)

    if not providers:
        raise ModelServiceError(
            "Study tools aren't configured yet. Add an API key in AI Engine Settings or ask the administrator."
        )
    if len(providers) == 1:
        return providers[0]
    return FallbackModelClient(providers), providers[0][1]


def render_ai_engine_settings() -> None:
    """Allow learners to pick unlimited local Ollama, fallback mode, or bring their own key."""
    with st.expander("⚡ Unlimited AI Engine & Model Settings"):
        st.caption(
            "Use Auto Fallback across configured providers, bring your own free API key "
            "(never saved to the database), or connect local Ollama for unlimited offline study."
        )
        current = st.session_state.get("custom_ai_config") or {}
        provider_options = ["auto", "gemini", "groq", "openrouter", "cloudflare", "ollama"]
        provider_labels = {
            "auto": "Auto (Smart Fallback Chain)",
            "gemini": "Google Gemini (Long-Context PDF)",
            "groq": "Groq (Ultra-Fast Llama 3.3)",
            "openrouter": "OpenRouter (Free & Pro Models)",
            "cloudflare": "Cloudflare Workers AI",
            "ollama": "Local Ollama (Unlimited Offline)",
        }
        default_idx = (
            provider_options.index(current.get("provider", "auto"))
            if current.get("provider", "auto") in provider_options
            else 0
        )
        provider = st.selectbox(
            "AI Provider",
            provider_options,
            index=default_idx,
            format_func=lambda p: provider_labels.get(p, p),
            key="ai_cfg_provider",
        )
        model_placeholders = {
            "auto": "Leave blank for provider default",
            "gemini": DEFAULT_GEMINI_MODEL,
            "groq": DEFAULT_GROQ_MODEL,
            "openrouter": DEFAULT_OPENROUTER_MODEL,
            "cloudflare": DEFAULT_CLOUDFLARE_MODEL,
            "ollama": DEFAULT_MODEL,
        }
        model_name = st.text_input(
            "Model override (optional)",
            value=current.get("model", ""),
            placeholder=model_placeholders.get(provider, ""),
            key="ai_cfg_model",
        )
        api_key = ""
        ollama_host = current.get("ollama_host", DEFAULT_OLLAMA_HOST)
        if provider == "ollama":
            ollama_host = st.text_input(
                "Ollama Host URL",
                value=ollama_host,
                placeholder=DEFAULT_OLLAMA_HOST,
                key="ai_cfg_ollama_host",
            )
        else:
            api_key = st.text_input(
                "Personal API Key (optional, kept in this session only)",
                value=current.get("api_key", ""),
                type="password",
                key="ai_cfg_api_key",
            )
        col1, col2 = st.columns(2)
        if col1.button("Save AI settings", use_container_width=True, key="save_ai_cfg"):
            st.session_state["custom_ai_config"] = {
                "provider": provider,
                "model": model_name.strip(),
                "api_key": api_key.strip(),
                "ollama_host": ollama_host.strip() or DEFAULT_OLLAMA_HOST,
            }
            st.success("AI engine settings updated for this session.")
        if col2.button("Reset to default", use_container_width=True, key="reset_ai_cfg"):
            st.session_state.pop("custom_ai_config", None)
            st.info("Reset to default app AI settings.")


def _commit_lesson(
    lesson: dict[str, Any],
    updated_lesson: dict[str, Any],
    store: SupabaseStore | None,
) -> bool:
    document_id = updated_lesson.get("document_id")
    if store is not None and document_id:
        try:
            store.save_lesson(document_id, updated_lesson)
        except SupabaseError as exc:
            st.error(
                "Your change was not saved to your account. Please try again. "
                f"Details: {exc}"
            )
            return False
    elif document_id and not _save_guest_lesson(document_id, updated_lesson):
        st.error("This PDF is no longer available in the current session.")
        return False

    lesson.clear()
    lesson.update(updated_lesson)
    return True


def _save_guest_lesson(
    document_id: str, lesson: dict[str, Any]
) -> bool:
    documents = st.session_state.get("guest_library", [])
    if not isinstance(documents, list):
        return False
    for document in documents:
        if isinstance(document, dict) and document.get("id") == document_id:
            document["lesson"] = copy.deepcopy(lesson)
            document["subject"] = lesson.get("subject", "Other")
            document["topic_name"] = lesson.get("topic_name", "")
            return True
    return False


def _ask_for_review(
    lesson: dict[str, Any],
    question_id: str,
    topic: dict[str, Any],
    question: dict[str, Any],
    selected_answer: str,
    store: SupabaseStore | None,
) -> None:
    section_index = question["section_index"]
    previous_review = lesson["reviews"].get(question_id)
    previous_explanation = (
        previous_review["explanation"] if isinstance(previous_review, dict) else None
    )
    try:
        client, model = _client_and_model()
        with st.spinner("Please wait..."):
            review = generate_concept_review(
                client=client,
                model=model,
                topic=topic,
                section_index=section_index,
                question=question,
                selected_answer=selected_answer,
                previous_explanation=previous_explanation,
            )
    except StudyContentError as exc:
        st.error(str(exc))
        return
    except ModelServiceError as exc:
        st.error(f"We couldn't create that explanation just now. {exc}")
        return

    updated_lesson = copy.deepcopy(lesson)
    review["round"] = (
        previous_review.get("round", 0) + 1 if isinstance(previous_review, dict) else 1
    )
    updated_lesson["reviews"][question_id] = review
    updated_lesson["review_answers"].pop(question_id, None)
    updated_lesson["review_skipped"].pop(question_id, None)
    if not _commit_lesson(lesson, updated_lesson, store):
        return
    st.rerun()


def _render_review(
    lesson: dict[str, Any],
    question_id: str,
    topic: dict[str, Any],
    original_question: dict[str, Any],
    store: SupabaseStore | None,
) -> None:
    review = lesson["reviews"].get(question_id)
    if not isinstance(review, dict):
        return

    section = topic["sections"][original_question["section_index"]]
    st.markdown(f"#### Review: {section['title']}")
    st.markdown(review["explanation"])

    review_question = review["quiz"]
    st.markdown(f"**Try a new question:** {review_question['question']}")
    answer_key = f"review-answer-{lesson['session_id']}-{question_id}-{review['round']}"
    feedback = lesson["review_answers"].get(question_id)

    if feedback is None:
        with st.form(key=f"review-form-{answer_key}"):
            choice = st.radio(
                "Choose one answer",
                review_question["choices"],
                index=None,
                key=answer_key,
                label_visibility="collapsed",
            )
            submitted = st.form_submit_button("Check review answer")

        if submitted:
            if choice is None:
                st.warning("Choose an answer before checking it.")
            else:
                updated_lesson = copy.deepcopy(lesson)
                updated_lesson["review_answers"][question_id] = {
                    "selected": choice,
                    "correct": choice
                    == review_question["choices"][review_question["answer_index"]],
                }
                if _commit_lesson(lesson, updated_lesson, store):
                    st.rerun()
        return

    if feedback["correct"]:
        st.success("Correct — you’ve got this concept!")
    else:
        st.error("Not quite yet. You can try another explanation or continue.")
        st.caption(
            "Your answer: "
            f"{feedback['selected']} · Correct answer: "
            f"{review_question['choices'][review_question['answer_index']]}"
        )
        st.write(review_question["explanation"])
        if lesson["review_skipped"].get(question_id):
            st.caption("You chose to continue without another review.")
            return

        retry, continue_col = st.columns(2)
        if retry.button("Explain it another way", key=f"retry-{answer_key}"):
            _ask_for_review(
                lesson,
                question_id,
                topic,
                review_question,
                feedback["selected"],
                store,
            )
        if continue_col.button("Continue lesson", key=f"continue-{answer_key}"):
            updated_lesson = copy.deepcopy(lesson)
            updated_lesson["review_skipped"][question_id] = True
            if _commit_lesson(lesson, updated_lesson, store):
                st.rerun()


def _render_quiz(
    lesson: dict[str, Any],
    topic_index: int,
    topic: dict[str, Any],
    store: SupabaseStore | None,
) -> None:
    st.markdown("### Quick quiz")
    for question_index, question in enumerate(topic["quiz"]):
        question_id = f"{topic_index}-{question_index}"
        st.markdown(f"**{question_index + 1}. {question['question']}**")
        feedback = lesson["answers"].get(question_id)
        if feedback is None:
            answer_key = (
                f"quiz-answer-{lesson['session_id']}-{question_id}"
            )
            with st.form(key=f"quiz-form-{answer_key}"):
                choice = st.radio(
                    "Choose one answer",
                    question["choices"],
                    index=None,
                    key=answer_key,
                    label_visibility="collapsed",
                )
                submitted = st.form_submit_button("Check answer")

            if submitted:
                if choice is None:
                    st.warning("Choose an answer before checking it.")
                else:
                    correct_answer = question["choices"][question["answer_index"]]
                    updated_lesson = copy.deepcopy(lesson)
                    updated_lesson["answers"][question_id] = {
                        "selected": choice,
                        "correct": choice == correct_answer,
                    }
                    if _commit_lesson(lesson, updated_lesson, store):
                        st.rerun()
            continue

        if feedback["correct"]:
            st.success(f"Correct — {feedback['selected']} · +10 XP")
        else:
            correct_answer = question["choices"][question["answer_index"]]
            st.error(f"Not quite. Your answer: {feedback['selected']}")
            st.caption(f"Correct answer: {correct_answer}")
        st.write(question["explanation"])

        if feedback["correct"]:
            continue

        if lesson["review_skipped"].get(question_id):
            st.caption("You chose to continue without reviewing this concept.")
            continue

        review = lesson["reviews"].get(question_id)
        if isinstance(review, dict):
            _render_review(lesson, question_id, topic, question, store)
            continue

        st.markdown("Would you like to study this concept again?")
        review_col, skip_col = st.columns(2)
        if review_col.button(
            "Yes, explain it again",
            key=f"review-{lesson['session_id']}-{question_id}",
        ):
            _ask_for_review(
                lesson,
                question_id,
                topic,
                question,
                feedback["selected"],
                store,
            )
        if skip_col.button(
            "Continue without review",
            key=f"skip-{lesson['session_id']}-{question_id}",
        ):
            updated_lesson = copy.deepcopy(lesson)
            updated_lesson["review_skipped"][question_id] = True
            if _commit_lesson(lesson, updated_lesson, store):
                st.rerun()


def _generate_quest_challenge(
    lesson: dict[str, Any],
    store: SupabaseStore | None,
) -> None:
    try:
        client, model = _client_and_model()
        with st.spinner("Please wait..."):
            questions = generate_quest_questions(
                client,
                model,
                lesson["topics"],
            )
    except StudyContentError as exc:
        st.error(str(exc))
        return
    except ModelServiceError as exc:
        st.error(f"We couldn't build fresh quest questions just now. {exc}")
        return

    updated_lesson = copy.deepcopy(lesson)
    updated_lesson["quest_quiz"] = questions
    updated_lesson["quest_answers"] = {}
    if _commit_lesson(lesson, updated_lesson, store):
        st.rerun()


def _render_quest_challenge(
    lesson: dict[str, Any],
    store: SupabaseStore | None,
) -> None:
    st.markdown("### ⚔️ Fresh quest challenge")
    st.caption(
        "These questions are generated separately from your PDF Tutor quiz. "
        "Each answer counts once toward your score."
    )
    questions = lesson.get("quest_quiz")
    if not isinstance(questions, list) or not questions:
        st.info("Ready to test yourself with a fresh set of quest questions?")
        if st.button(
            "✨ Generate fresh quest questions",
            type="primary",
            key=f"generate-quest-{lesson['session_id']}",
        ):
            _generate_quest_challenge(lesson, store)
        return

    answers = lesson.get("quest_answers")
    if not isinstance(answers, dict):
        answers = {}
    correct_count = sum(
        isinstance(answer, dict) and answer.get("correct") is True
        for answer in answers.values()
    )
    st.progress(len(answers) / len(questions))
    st.caption(
        f"Quest score: {correct_count} of {len(questions)} · "
        f"{len(answers)} answered"
    )

    for question_index, question in enumerate(questions):
        question_id = str(question_index)
        topic = lesson["topics"][question["topic_index"]]
        feedback = answers.get(question_id)
        st.markdown(
            f"**{question_index + 1}. {topic['title']}: {question['question']}**"
        )
        if feedback is None:
            answer_key = (
                f"quest-answer-{lesson['session_id']}-{question_index}"
            )
            with st.form(key=f"quest-form-{answer_key}"):
                choice = st.radio(
                    "Choose one answer",
                    question["choices"],
                    index=None,
                    key=answer_key,
                    label_visibility="collapsed",
                )
                submitted = st.form_submit_button("Lock in answer")
            if submitted:
                if choice is None:
                    st.warning("Choose an answer before locking it in.")
                else:
                    updated_lesson = copy.deepcopy(lesson)
                    updated_lesson.setdefault("quest_answers", {})
                    updated_lesson["quest_answers"][question_id] = {
                        "selected": choice,
                        "correct": choice
                        == question["choices"][question["answer_index"]],
                    }
                    if _commit_lesson(lesson, updated_lesson, store):
                        st.rerun()
            continue

        if feedback.get("correct"):
            st.success(f"Correct — +10 XP · {feedback['selected']}")
        else:
            st.error(f"Not quite — your answer: {feedback['selected']}")
            st.caption(
                "Correct answer: "
                f"{question['choices'][question['answer_index']]}"
            )
        st.write(question["explanation"])

    if len(answers) == len(questions):
        st.success(
            f"Quest complete! You earned {correct_count * 10} XP from this challenge."
        )


def _missed_questions(
    lesson: dict[str, Any],
) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    missed: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for topic_index, topic in enumerate(lesson["topics"]):
        for question_index, question in enumerate(topic["quiz"]):
            question_id = f"{topic_index}-{question_index}"
            answer = lesson["answers"].get(question_id)
            if answer is not None and not answer["correct"]:
                missed.append((question_id, topic, question))
    return missed


def _render_revision_practice(
    lesson: dict[str, Any], store: SupabaseStore | None
) -> None:
    missed = _missed_questions(lesson)
    st.divider()
    st.markdown("### Revision practice")
    if not missed:
        st.success("All your first-attempt answers were correct. Nothing to revise!")
        return

    revision_answers = lesson.setdefault("revision_answers", {})
    corrected_count = sum(
        1
        for question_id, _topic, _question in missed
        if revision_answers.get(question_id, {}).get("correct")
    )
    st.write(f"Retry the {len(missed)} question(s) you missed.")
    st.progress(corrected_count / len(missed))
    st.caption(f"{corrected_count} of {len(missed)} missed questions corrected")

    for question_id, topic, question in missed:
        original_answer = lesson["answers"][question_id]
        revision_answer = revision_answers.get(question_id)
        section = topic["sections"][question["section_index"]]
        with st.expander(f"{topic['title']}: {question['question']}"):
            st.markdown(f"**Review this concept: {section['title']}**")
            st.write(section["explanation"])

            if isinstance(revision_answer, dict) and revision_answer.get("correct"):
                st.success("Correct on revision! · +15 XP")
                continue
            if isinstance(revision_answer, dict):
                st.warning("Not quite yet. Review the concept and try again.")
            else:
                st.caption(f"Your first answer was: {original_answer['selected']}")

            attempts = (
                revision_answer.get("attempts", 0)
                if isinstance(revision_answer, dict)
                else 0
            )
            answer_key = (
                f"revision-answer-{lesson['session_id']}-{question_id}-{attempts}"
            )
            with st.form(key=f"revision-form-{answer_key}"):
                choice = st.radio(
                    "Choose one answer",
                    question["choices"],
                    index=None,
                    key=answer_key,
                    label_visibility="collapsed",
                )
                submitted = st.form_submit_button("Check revision answer")

            if submitted:
                if choice is None:
                    st.warning("Choose an answer before checking it.")
                else:
                    updated_lesson = copy.deepcopy(lesson)
                    updated_lesson["revision_answers"][question_id] = {
                        "selected": choice,
                        "correct": choice
                        == question["choices"][question["answer_index"]],
                        "attempts": attempts + 1,
                    }
                    if _commit_lesson(lesson, updated_lesson, store):
                        st.rerun()


def get_pdf_text_for_document(
    document: dict[str, Any],
    store: SupabaseStore | None,
) -> str:
    document_id = str(document.get("id") or "")
    cache = st.session_state.setdefault("pdf_text_cache", {})
    if document_id and isinstance(cache.get(document_id), str) and cache[document_id]:
        return cache[document_id]
    pdf_bytes = document.get("pdf_bytes")
    if not isinstance(pdf_bytes, (bytes, bytearray)) and store is not None:
        pdf_bytes = store.download_document(document)
    if not isinstance(pdf_bytes, (bytes, bytearray)):
        return ""
    text = extract_pdf_text(bytes(pdf_bytes))
    if document_id:
        cache[document_id] = text
    return text


def _text_items(value: Any) -> list[str]:
    """Return the non-empty strings from a stored list (old lessons may lack it)."""
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _render_video_suggestions(topic: dict[str, Any], subject: str) -> None:
    suggestions = build_video_suggestions(
        subject,
        str(topic.get("title", "")),
        topic.get("video_search_queries"),
    )
    st.markdown("#### 🎬 Watch & learn")
    st.caption(
        "These links open YouTube searches, so you always get current videos. "
        "Pick one that matches your syllabus and level."
    )
    st.markdown(
        "**Search for this topic**\n\n"
        + "\n".join(f"- [▶ {item['label']}]({item['url']})" for item in suggestions["searches"])
    )
    st.markdown(
        "**Trusted channels for this subject**\n\n"
        + "\n".join(
            f"- [{item['label']}]({item['url']}) — {item['note']}"
            for item in suggestions["channels"]
        )
    )


def _render_topic_details(topic: dict[str, Any], subject: str = "") -> None:
    detailed_summary = topic.get("detailed_summary")
    if isinstance(detailed_summary, str) and detailed_summary.strip():
        # AI text must be escaped before it is placed inside HTML.
        st.markdown(
            '<div class="sq-callout"><strong>The big picture</strong><br>'
            f"{html.escape(detailed_summary.strip())}</div>",
            unsafe_allow_html=True,
        )

    sections = topic.get("sections", [])
    st.markdown("### 📖 Learn it")
    for number, section in enumerate(sections, start=1):
        st.markdown(f"#### {number}. {section['title']}")
        st.markdown(section["explanation"])

    key_terms = [
        term for term in (topic.get("key_terms") or []) if isinstance(term, dict)
    ]
    if key_terms:
        st.markdown("#### 🔑 Key terms")
        st.markdown(
            "\n".join(
                f"- **{term.get('term', '')}** — {term.get('definition', '')}"
                for term in key_terms
            )
        )

    theorems = topic.get("theorems")
    if isinstance(theorems, list) and theorems:
        st.markdown("#### 📐 Theorems, rules & formulas")
        for theorem in theorems:
            if not isinstance(theorem, dict):
                continue
            with st.container(border=True):
                st.markdown(f"**{theorem.get('name', 'Key Theorem')}**")
                if theorem.get("statement"):
                    st.write(theorem["statement"])
                if theorem.get("formula_latex"):
                    st.latex(theorem["formula_latex"])
                if theorem.get("intuition"):
                    st.markdown(f"💡 **How to think about it:** {theorem['intuition']}")

    examples = topic.get("worked_examples")
    if isinstance(examples, list) and examples:
        st.markdown("#### 🧮 Worked examples")
        for idx, example in enumerate(examples, start=1):
            if not isinstance(example, dict):
                continue
            with st.container(border=True):
                st.markdown(f"**Example {idx}:** {example.get('problem', '')}")
                for step_num, step in enumerate(example.get("steps") or [], start=1):
                    st.markdown(f"{step_num}. {step}")
                if example.get("final_answer"):
                    st.success(f"Final answer: {example['final_answer']}")

    mistakes = _text_items(topic.get("common_mistakes"))
    if mistakes:
        st.markdown("#### ⚠️ Common mistakes to avoid")
        st.markdown("\n".join(f"- {item}" for item in mistakes))

    takeaways = _text_items(topic.get("key_takeaways"))
    if takeaways:
        st.markdown("#### ✅ Remember this")
        st.markdown("\n".join(f"- {item}" for item in takeaways))

    _render_video_suggestions(topic, subject)


def _build_flashcards(lesson: dict[str, Any]) -> list[dict[str, str]]:
    cards: list[dict[str, str]] = []
    for topic in lesson.get("topics", []):
        if not isinstance(topic, dict):
            continue
        topic_title = topic.get("title", "Topic")
        for theorem in topic.get("theorems") or []:
            if isinstance(theorem, dict) and (theorem.get("statement") or theorem.get("formula_latex")):
                back = "\n\n".join(
                    part
                    for part in (
                        theorem.get("statement", ""),
                        f"$${theorem['formula_latex']}$$" if theorem.get("formula_latex") else "",
                        theorem.get("intuition", ""),
                    )
                    if part
                )
                cards.append(
                    {
                        "tag": f"{topic_title} · Theorem",
                        "front": theorem.get("name", "Key Theorem"),
                        "back": back,
                    }
                )
        key_terms = [
            term
            for term in (topic.get("key_terms") or [])
            if isinstance(term, dict) and term.get("term") and term.get("definition")
        ]
        for term in key_terms:
            cards.append(
                {
                    "tag": f"{topic_title} · Key term",
                    "front": f"What does **{term['term']}** mean?",
                    "back": term["definition"],
                }
            )
        if not key_terms:
            # Older lessons have no key terms; fall back to the section text.
            for section in topic.get("sections") or []:
                if isinstance(section, dict) and section.get("explanation"):
                    cards.append(
                        {
                            "tag": f"{topic_title} · Concept",
                            "front": section.get("title", "Concept"),
                            "back": section["explanation"],
                        }
                    )
        for q in topic.get("quiz") or []:
            if isinstance(q, dict) and q.get("choices"):
                ans = q["choices"][q["answer_index"]]
                cards.append(
                    {
                        "tag": f"{topic_title} · Quiz Recall",
                        "front": q.get("question", ""),
                        "back": f"**Answer:** {ans}\n\n{q.get('explanation', '')}",
                    }
                )
    return cards


def _render_flashcards(lesson: dict[str, Any]) -> None:
    cards = _build_flashcards(lesson)
    if not cards:
        st.info("Build a lesson first to unlock instant flashcards.")
        return
    session_id = lesson.get("session_id", "lesson")
    idx_key = f"flashcard-idx-{session_id}"
    flip_key = f"flashcard-flip-{session_id}"
    current_idx = int(st.session_state.get(idx_key, 0)) % len(cards)
    flipped = bool(st.session_state.get(flip_key, False))
    card = cards[current_idx]

    st.caption(f"Card {current_idx + 1} of {len(cards)} · {card['tag']}")
    with st.container(border=True):
        st.markdown(f"#### {'Answer & Explanation' if flipped else 'Prompt / Concept'}")
        st.markdown(card["back"] if flipped else card["front"])

    c1, c2, c3 = st.columns(3)
    if c1.button("⬅️ Previous", key=f"fc-prev-{session_id}", use_container_width=True):
        st.session_state[idx_key] = (current_idx - 1) % len(cards)
        st.session_state[flip_key] = False
        st.rerun()
    if c2.button(
        "🔄 Show Question" if flipped else "✨ Reveal Answer",
        type="primary",
        key=f"fc-flip-{session_id}",
        use_container_width=True,
    ):
        st.session_state[flip_key] = not flipped
        st.rerun()
    if c3.button("Next ➡️", key=f"fc-next-{session_id}", use_container_width=True):
        st.session_state[idx_key] = (current_idx + 1) % len(cards)
        st.session_state[flip_key] = False
        st.rerun()


def _render_pdf_chat(
    lesson: dict[str, Any],
    store: SupabaseStore | None,
) -> None:
    st.markdown("### 💬 Ask AI Tutor")
    st.caption(
        "Ask doubts, request simpler analogies, step-by-step proofs, or extra practice questions from this PDF."
    )
    history = lesson.get("chat_history")
    if not isinstance(history, list):
        history = []

    quick_prompts = [
        "Summarize the hardest theorem in simple words",
        "Walk me through a solved example step by step",
        "What are the 3 most exam-important concepts here?",
    ]
    qcols = st.columns(len(quick_prompts))
    queued_prompt: str | None = None
    for idx, (col, prompt_text) in enumerate(zip(qcols, quick_prompts)):
        if col.button(
            prompt_text,
            key=f"chat-chip-{lesson.get('session_id', 's')}-{idx}",
            use_container_width=True,
        ):
            queued_prompt = prompt_text

    for turn in history:
        if not isinstance(turn, dict):
            continue
        role = "assistant" if turn.get("role") == "assistant" else "user"
        with st.chat_message(role):
            st.markdown(turn.get("content", ""))

    user_question = st.chat_input(
        "Ask anything about this PDF, theorem, or quiz question...",
        key=f"pdf-chat-input-{lesson.get('session_id', 's')}",
    )
    prompt_to_send = queued_prompt or user_question
    if not prompt_to_send:
        return

    source_text = ""
    doc_id = lesson.get("document_id")
    cache = st.session_state.get("pdf_text_cache", {})
    if doc_id and isinstance(cache, dict) and isinstance(cache.get(doc_id), str):
        source_text = cache[doc_id]
    elif doc_id and store is not None:
        try:
            doc = store.get_document(doc_id)
            if doc:
                source_text = get_pdf_text_for_document(doc, store)
        except (SupabaseError, StudyContentError):
            source_text = ""

    try:
        client, model = _client_and_model()
        with st.spinner("Tutor is thinking..."):
            reply = answer_pdf_question(
                client=client,
                model=model,
                question=prompt_to_send,
                source_text=source_text,
                lesson=lesson,
                chat_history=history,
            )
    except (StudyContentError, ModelServiceError) as exc:
        st.error(str(exc))
        return

    updated_lesson = copy.deepcopy(lesson)
    updated_history = list(updated_lesson.get("chat_history") or [])
    updated_history.append({"role": "user", "content": prompt_to_send})
    updated_history.append({"role": "assistant", "content": reply})
    updated_lesson["chat_history"] = updated_history[-30:]
    if _commit_lesson(lesson, updated_lesson, store):
        st.rerun()


def _render_lesson(
    lesson: dict[str, Any],
    store: SupabaseStore | None,
    quest_mode: str = "explore",
) -> None:
    st.divider()
    st.subheader(lesson["title"])
    subject = lesson.get("subject", "Other")
    if store is not None and lesson.get("document_id"):
        st.caption(
            f"{subject}"
            + (f" · {lesson['topic_name']}" if lesson.get("topic_name") else "")
            + f" · Lesson from {lesson['filename']} · "
            "Saved to your private library"
        )
    else:
        st.caption(
            f"{subject}"
            + (f" · {lesson['topic_name']}" if lesson.get("topic_name") else "")
            + f" · Lesson from {lesson['filename']} · "
            "Kept in this session only"
        )

    if quest_mode == "challenge":
        _render_quest_challenge(lesson, store)
        return

    if quest_mode == "discovery":
        st.markdown("### 🧭 Explore the lesson")
        for topic_index, topic in enumerate(lesson["topics"]):
            with st.expander(
                f"Topic {topic_index + 1}: {topic['title']}",
                expanded=topic_index == 0,
            ):
                _render_topic_details(topic, subject)
        _render_quest_challenge(lesson, store)
        return

    total_questions = sum(len(topic["quiz"]) for topic in lesson["topics"])
    answered_questions = len(lesson["answers"])
    st.progress(answered_questions / total_questions)
    st.caption(f"Quiz progress: {answered_questions} of {total_questions} answered")
    if answered_questions == total_questions:
        correct_count = sum(answer["correct"] for answer in lesson["answers"].values())
        st.success(f"Main quiz complete: {correct_count} of {total_questions} correct.")

    if quest_mode == "revision":
        st.markdown("### Revision rescue")
        if answered_questions < total_questions:
            st.info("Finish the first quiz before starting revision practice.")
        else:
            _render_revision_practice(lesson, store)
        return

    learn_tab, chat_tab, flash_tab = st.tabs(
        ["📖 Topics, Theorems & Quiz", "💬 Ask AI Tutor", "🃏 Flashcards"]
    )
    with learn_tab:
        for topic_index, topic in enumerate(lesson["topics"]):
            with st.expander(
                f"Topic {topic_index + 1}: {topic['title']}",
                expanded=topic_index == 0,
            ):
                if quest_mode == "explore":
                    _render_topic_details(topic, subject)
                _render_quiz(lesson, topic_index, topic, store)

        if answered_questions == total_questions and quest_mode == "explore":
            _render_revision_practice(lesson, store)
    with chat_tab:
        _render_pdf_chat(lesson, store)
    with flash_tab:
        _render_flashcards(lesson)


def _build_lesson_from_pdf(
    pdf_bytes: bytes,
    filename: str,
    store: SupabaseStore | None,
    document_id: str | None = None,
    subject_override: str | None = None,
    topic_override: str | None = None,
) -> None:
    progress = st.progress(0.0)

    def report_progress(fraction: float, _message: str) -> None:
        progress.progress(0.05 + fraction * 0.9)

    try:
        client, model = _client_and_model()
        pdf_text = extract_pdf_text(pdf_bytes)
        if store is not None and document_id is None:
            document = store.add_document(filename, pdf_bytes)
            document_id = document["id"]
            st.session_state["pdf_tutor_document_id"] = document_id
        elif store is None and document_id is None:
            document_id = uuid.uuid4().hex
            guest_documents = st.session_state.get("guest_library")
            if not isinstance(guest_documents, list):
                guest_documents = []
                st.session_state["guest_library"] = guest_documents
            guest_documents.append(
                {
                    "id": document_id,
                    "filename": filename,
                    "pdf_bytes": pdf_bytes,
                    "subject": subject_override or "Unclassified",
                    "topic_name": topic_override or "",
                    "lesson": None,
                }
            )
            st.session_state["pdf_tutor_document_id"] = document_id
        if document_id:
            st.session_state.setdefault("pdf_text_cache", {})[document_id] = pdf_text
        guide = generate_study_guide(
            client=client,
            model=model,
            pdf_text=pdf_text,
            progress_callback=report_progress,
            subject_hint=(
                ""
                if not subject_override
                or subject_override == "Unclassified"
                else subject_override
            ),
            topic_hint=topic_override or "",
        )
        if subject_override and subject_override != "Unclassified":
            guide["subject"] = subject_override
        guide["topic_name"] = topic_override or ""
    except StudyContentError as exc:
        progress.empty()
        st.error(str(exc))
        return
    except ModelServiceError as exc:
        progress.empty()
        st.error(str(exc))
        return
    except SupabaseError as exc:
        progress.empty()
        st.error(f"Could not save this PDF to your private library: {exc}")
        return

    progress.empty()
    lesson: dict[str, Any] = {
        **guide,
        "filename": filename,
        "session_id": uuid.uuid4().hex[:10],
        "answers": {},
        "revision_answers": {},
        "reviews": {},
        "review_answers": {},
        "review_skipped": {},
        "quest_answers": {},
        "chat_history": [],
        "cram_answers": {},
    }
    if document_id:
        lesson["document_id"] = document_id

    st.session_state["pdf_tutor_lesson"] = lesson
    if store is not None and document_id:
        try:
            store.save_lesson(document_id, lesson)
        except SupabaseError as exc:
            st.error(
                "The PDF is saved, but its lesson and progress could not be saved "
                f"yet. Details: {exc}"
            )
        else:
            st.rerun()
    elif document_id and not _save_guest_lesson(document_id, lesson):
        st.error("The lesson could not be saved to this session's Study Library.")


def _restore_lesson(
    document: dict[str, Any],
) -> dict[str, Any] | None:
    saved_lesson = document.get("lesson")
    if not isinstance(saved_lesson, dict):
        return None

    lesson = copy.deepcopy(saved_lesson)
    lesson["document_id"] = document["id"]
    lesson["filename"] = document["filename"]
    lesson.setdefault("subject", document.get("subject", "Other"))
    lesson.setdefault("session_id", uuid.uuid4().hex[:10])
    lesson.setdefault("answers", {})
    lesson.setdefault("revision_answers", {})
    lesson.setdefault("reviews", {})
    lesson.setdefault("review_answers", {})
    lesson.setdefault("review_skipped", {})
    lesson.setdefault("topic_name", document.get("topic_name", ""))
    lesson.setdefault("quest_answers", {})
    lesson.setdefault("chat_history", [])
    lesson.setdefault("cram_answers", {})
    return lesson


def render_pdf_tutor(store: SupabaseStore | None = None) -> None:
    st.markdown(
        '<div class="eyebrow">Learn from your own material</div><h1>PDF tutor</h1>',
        unsafe_allow_html=True,
    )
    st.write(
        "Upload a text-based PDF to get detailed topic summaries, theorems, solved examples, "
        "interactive AI Q&A, flashcards, and topic quizzes."
    )
    render_ai_engine_settings()
    provider = _setting("STUDYQUEST_AI_PROVIDER", "gemini").lower()
    if provider == "ollama":
        st.info(
            "Your PDF is processed by the study tool configured for this device "
            "and isn't sent to a cloud service. Avoid uploading sensitive material."
        )
    else:
        st.info(
            "Text from your PDF is sent to the study service configured for this "
            "app to create lessons and quizzes. Avoid uploading sensitive or "
            "confidential documents."
        )
    st.caption("Larger PDFs can take longer to prepare. Service usage limits may apply.")

    if store is not None:
        st.caption(
            "Your source PDF, lesson, quiz answers, and revision answers are saved "
            "in your private Study Library."
        )
        document_id = st.session_state.get("pdf_tutor_document_id")
        if document_id:
            try:
                document = store.get_document(document_id)
            except SupabaseError as exc:
                st.error(f"Could not open this Study Library PDF: {exc}")
                document = None
            if document is None:
                st.session_state.pop("pdf_tutor_document_id", None)
            elif document.get("lesson") is None:
                st.info(
                    f"{document['filename']} is in your library. Build a lesson "
                    "from it below."
                )
                if st.button(
                    "Build lesson from library PDF",
                    type="primary",
                    key=f"build-library-document-{document_id}",
                ):
                    try:
                        pdf_bytes = store.download_document(document)
                    except SupabaseError as exc:
                        st.error(str(exc))
                    else:
                        _build_lesson_from_pdf(
                            pdf_bytes,
                            document["filename"],
                            store,
                            document_id,
                            document.get("subject"),
                            document.get("topic_name"),
                        )
            else:
                lesson = _restore_lesson(document)
                if lesson is not None:
                    current_lesson = st.session_state.get("pdf_tutor_lesson")
                    if (
                        not isinstance(current_lesson, dict)
                        or current_lesson.get("document_id") != document_id
                    ):
                        st.session_state["pdf_tutor_lesson"] = lesson
                    st.success(
                        f"Reopened your saved lesson for {document['filename']}."
                    )
    else:
        st.caption(
            "Sign in to keep your PDFs, lessons, and progress saved between visits."
        )
        document_id = st.session_state.get("pdf_tutor_document_id")
        if document_id:
            guest_documents = st.session_state.get("guest_library", [])
            document = None
            if isinstance(guest_documents, list):
                document = next(
                    (
                        item
                        for item in guest_documents
                        if isinstance(item, dict)
                        and item.get("id") == document_id
                    ),
                    None,
                )
            if document is None:
                st.session_state.pop("pdf_tutor_document_id", None)
            elif isinstance(document.get("lesson"), dict):
                lesson = _restore_lesson(document)
                if lesson is not None:
                    current_lesson = st.session_state.get("pdf_tutor_lesson")
                    if (
                        not isinstance(current_lesson, dict)
                        or current_lesson.get("document_id") != document_id
                    ):
                        st.session_state["pdf_tutor_lesson"] = lesson
                    st.success(f"Reopened your session lesson for {document['filename']}.")
            elif st.button(
                "Build lesson from library PDF",
                type="primary",
                key=f"build-guest-document-{document_id}",
            ):
                _build_lesson_from_pdf(
                    document["pdf_bytes"],
                    document["filename"],
                    None,
                    document_id,
                    document.get("subject"),
                    document.get("topic_name"),
                )

    uploaded_pdf = st.file_uploader(
        "Choose a PDF",
        type=["pdf"],
        key="pdf_tutor_upload",
        help="PDFs are limited to 20 MB, 1000 pages, and 1,000,000 characters of selectable text. Scanned PDFs are not supported yet.",
    )
    if uploaded_pdf is not None:
        st.caption(f"Selected: {uploaded_pdf.name} ({uploaded_pdf.size:,} bytes)")
        if st.button("✨ Build my lesson", type="primary", key="build_pdf_lesson"):
            st.session_state["pdf_tutor_quest_mode"] = "explore"
            _build_lesson_from_pdf(
                uploaded_pdf.getvalue(),
                uploaded_pdf.name,
                store,
            )

    lesson = st.session_state.get("pdf_tutor_lesson")
    if lesson:
        quest_mode = st.session_state.get("pdf_tutor_quest_mode", "explore")
        if quest_mode == "challenge":
            st.markdown("### ⚔️ Quick challenge")
        elif quest_mode == "discovery":
            st.markdown("### 🧭 Discovery quest")
        elif quest_mode == "revision":
            st.markdown("### 🛡️ Revision rescue")
        else:
            st.markdown("### 🧭 Discovery quest")
        _render_lesson(lesson, store, quest_mode)
