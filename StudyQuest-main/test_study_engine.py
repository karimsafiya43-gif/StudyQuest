import io
import json
import os
import unittest
from urllib.error import URLError
from unittest.mock import Mock, patch

from pypdf import PdfWriter
from streamlit.errors import StreamlitSecretNotFoundError

from pdf_tutor import _commit_lesson, _missed_questions, _setting
from study_storage import SupabaseError
from study_engine import (
    CloudflareWorkersAIClient,
    GeminiClient,
    LocalModelError,
    OllamaClient,
    StudyContentError,
    extract_pdf_text,
    generate_quest_questions,
    generate_study_guide,
    split_pdf_text,
)


class FakeClient:
    def __init__(self, content):
        self.contents = content if isinstance(content, list) else [content]
        self.calls = []

    def complete_json(self, model, system_prompt, user_prompt):
        self.calls.append(
            {
                "model": model,
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
            }
        )
        content_index = min(len(self.calls) - 1, len(self.contents) - 1)
        return json.loads(self.contents[content_index])


class FakePage:
    def __init__(self, text="sample text"):
        self.text = text

    def extract_text(self):
        return self.text


class FakeReader:
    is_encrypted = False

    def __init__(self, page_count, page_text="sample text"):
        self.pages = [FakePage(page_text) for _ in range(page_count)]


def valid_guide_payload():
    return {
        "document_title": "Plants",
        "subject": "Biology",
        "topics": [
            {
                "title": "Photosynthesis",
                "sections": [
                    {
                        "title": "How plants make food",
                        "explanation": "Plants use light to make sugar.",
                    }
                ],
                "quiz": [
                    {
                        "question": "What provides energy for this process?",
                        "choices": ["Sunlight", "Sound", "Wind", "Soil"],
                        "answer_index": 0,
                        "section_index": 0,
                        "explanation": "Light provides the energy.",
                    }
                ],
            }
        ],
    }


class StudyEngineTests(unittest.TestCase):
    def test_extract_pdf_rejects_scanned_or_empty_text(self):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        pdf_buffer = io.BytesIO()
        writer.write(pdf_buffer)

        with self.assertRaisesRegex(StudyContentError, "No selectable text"):
            extract_pdf_text(pdf_buffer.getvalue())

    @patch("study_engine.PdfReader", return_value=FakeReader(1000))
    def test_extract_pdf_accepts_1000_pages(self, _reader):
        extracted = extract_pdf_text(b"pdf")

        self.assertIn("[Page 1000]", extracted)

    @patch("study_engine.PdfReader", return_value=FakeReader(1000, "x" * 150))
    def test_extract_pdf_accepts_more_than_old_text_limit(self, _reader):
        extracted = extract_pdf_text(b"pdf")

        self.assertGreater(len(extracted), 100_000)

    @patch("study_engine.PdfReader", return_value=FakeReader(1000, "x" * 1001))
    def test_extract_pdf_rejects_more_than_one_million_characters(self, _reader):
        with self.assertRaisesRegex(StudyContentError, "1,000,000 characters"):
            extract_pdf_text(b"pdf")

    @patch("study_engine.PdfReader", return_value=FakeReader(1001))
    def test_extract_pdf_rejects_more_than_1000_pages(self, _reader):
        with self.assertRaisesRegex(StudyContentError, "no more than 1000 pages"):
            extract_pdf_text(b"pdf")

    def test_guide_generation_validates_and_returns_topics(self):
        client = FakeClient(json.dumps(valid_guide_payload()))

        guide = generate_study_guide(client, "test-model", "[Page 1]\nPlants use sunlight.")

        self.assertEqual(guide["title"], "Plants")
        self.assertEqual(guide["subject"], "Biology")
        self.assertEqual(guide["topics"][0]["title"], "Photosynthesis")
        self.assertEqual(guide["topics"][0]["quiz"][0]["answer_index"], 0)

    def test_guide_progress_uses_clear_provider_neutral_copy(self):
        client = FakeClient(json.dumps(valid_guide_payload()))
        progress = []

        generate_study_guide(
            client,
            "test-model",
            "[Page 1]\nPlants use sunlight.",
            progress_callback=lambda fraction, message: progress.append(message),
        )

        self.assertEqual(progress[0], "Reviewing your PDF for key ideas...")
        self.assertNotIn("Gemini", progress[0])

    def test_guide_generation_rejects_invalid_answer_index(self):
        payload = valid_guide_payload()
        payload["topics"][0]["quiz"][0]["answer_index"] = 4
        client = FakeClient(json.dumps(payload))

        with self.assertRaisesRegex(StudyContentError, "invalid answer key"):
            generate_study_guide(client, "test-model", "[Page 1]\nPlants use sunlight.")

    def test_guide_generation_uses_other_for_unsupported_subjects(self):
        payload = valid_guide_payload()
        payload["subject"] = "Unlisted subject"
        guide = generate_study_guide(
            FakeClient(json.dumps(payload)),
            "test-model",
            "[Page 1]\nPlants use sunlight.",
        )

        self.assertEqual(guide["subject"], "Other")

    def test_quest_generation_creates_questions_separate_from_pdf_quiz(self):
        payload = {
            "topics": [
                {
                    "questions": [
                        {
                            "question": "How would a plant respond to reduced light?",
                            "choices": [
                                "It would make less sugar",
                                "It would make more sugar",
                                "It would stop absorbing water",
                                "It would produce sound",
                            ],
                            "answer_index": 0,
                            "section_index": 0,
                            "explanation": "Light powers sugar production.",
                        },
                        {
                            "question": "Which observation best shows stored energy?",
                            "choices": [
                                "Sugar in the plant",
                                "Noise near the plant",
                                "Wind around the plant",
                                "Water outside the plant",
                            ],
                            "answer_index": 0,
                            "section_index": 0,
                            "explanation": "Sugar stores chemical energy.",
                        },
                    ]
                }
            ]
        }
        client = FakeClient(json.dumps(payload))
        topics = valid_guide_payload()["topics"]

        questions = generate_quest_questions(client, "test-model", topics)

        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0]["topic_index"], 0)
        self.assertNotEqual(
            questions[0]["question"],
            topics[0]["quiz"][0]["question"],
        )
        self.assertIn(
            topics[0]["quiz"][0]["question"],
            client.calls[0]["user_prompt"],
        )

    def test_quest_generation_rejects_repeated_pdf_tutor_questions(self):
        question = {
            "question": "What provides energy for this process?",
            "choices": ["Sunlight", "Sound", "Wind", "Soil"],
            "answer_index": 0,
            "section_index": 0,
            "explanation": "Light provides the energy.",
        }
        client = FakeClient(
            json.dumps(
                {
                    "topics": [
                        {"questions": [question, {**question, "question": "Another?"}]}
                    ]
                }
            )
        )

        with self.assertRaisesRegex(StudyContentError, "repeated a question"):
            generate_quest_questions(
                client,
                "test-model",
                valid_guide_payload()["topics"],
            )

    def test_long_pdf_is_summarized_in_chunks_before_guide_generation(self):
        guide_payload = json.dumps(valid_guide_payload())
        client = FakeClient(
            [
                json.dumps({"notes": ["Photosynthesis converts light into energy."]}),
                json.dumps({"notes": ["Plants store energy as glucose."]}),
                guide_payload,
            ]
        )
        pdf_text = "[Page 1]\n" + ("Photosynthesis converts light into energy. " * 1000)
        progress_updates = []

        guide = generate_study_guide(
            client,
            "test-model",
            pdf_text,
            progress_callback=lambda fraction, message: progress_updates.append(
                (fraction, message)
            ),
        )

        self.assertEqual(len(client.calls), 3)
        final_prompt = client.calls[-1]["user_prompt"]
        self.assertIn("Photosynthesis converts light into energy.", final_prompt)
        self.assertIn("Plants store energy as glucose.", final_prompt)
        self.assertEqual(guide["title"], "Plants")
        self.assertEqual(progress_updates[-1][0], 1.0)

    def test_gemini_long_context_avoids_redundant_chunk_summarization(self):
        client = GeminiClient("test-key")
        pdf_text = "Long document text. " * 2500

        with patch.object(
            client,
            "complete_json",
            return_value=valid_guide_payload(),
        ) as complete_json:
            guide = generate_study_guide(client, "gemini-3.5-flash-lite", pdf_text)

        self.assertEqual(guide["title"], "Plants")
        self.assertEqual(complete_json.call_count, 1)
        self.assertIn(pdf_text, complete_json.call_args.args[2])

    def test_chunker_keeps_chunks_under_size_limit(self):
        text = "word " * 100

        chunks = split_pdf_text(text, max_chunk_chars=40)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 40 for chunk in chunks))

    @patch("study_engine.urlopen")
    def test_ollama_client_requests_json_from_local_service(self, urlopen_mock):
        response_body = {
            "message": {"content": json.dumps({"notes": ["A local note"]})}
        }
        urlopen_mock.return_value = io.BytesIO(json.dumps(response_body).encode("utf-8"))
        client = OllamaClient("http://127.0.0.1:11434/")

        result = client.complete_json("qwen2.5:3b", "system", "lesson")

        request = urlopen_mock.call_args.args[0]
        request_body = json.loads(request.data)
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(request_body["model"], "qwen2.5:3b")
        self.assertEqual(request_body["format"], "json")
        self.assertFalse(request_body["stream"])
        self.assertEqual(request_body["options"]["num_predict"], 2_048)
        self.assertEqual(result, {"notes": ["A local note"]})

    @patch("study_engine.urlopen", side_effect=URLError("connection refused"))
    def test_ollama_client_reports_service_unavailable(self, _urlopen_mock):
        client = OllamaClient()

        with self.assertRaisesRegex(LocalModelError, "study service is temporarily unavailable"):
            client.complete_json("qwen2.5:3b", "system", "lesson")

    @patch("study_engine.urlopen")
    def test_cloudflare_client_requests_json_without_extra_dependencies(self, urlopen_mock):
        response_body = {
            "choices": [
                {"message": {"content": json.dumps({"notes": ["A hosted note"]})}}
            ]
        }
        urlopen_mock.return_value = io.BytesIO(json.dumps(response_body).encode("utf-8"))
        client = CloudflareWorkersAIClient("account/id", "secret-token")

        result = client.complete_json(
            "@cf/ibm-granite/granite-4.0-h-micro",
            "system",
            "lesson",
        )

        request = urlopen_mock.call_args.args[0]
        request_body = json.loads(request.data)
        self.assertIn("/accounts/account%2Fid/ai/v1/chat/completions", request.full_url)
        self.assertEqual(request.get_header("Authorization"), "Bearer secret-token")
        self.assertEqual(
            request_body["model"],
            "@cf/ibm-granite/granite-4.0-h-micro",
        )
        self.assertEqual(
            request_body["response_format"],
            {"type": "json_object"},
        )
        self.assertEqual(result, {"notes": ["A hosted note"]})

    @patch("study_engine.urlopen")
    def test_gemini_client_requests_structured_json(self, urlopen_mock):
        response_body = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": json.dumps({"notes": ["A Gemini note"]})}
                        ]
                    },
                    "finishReason": "STOP",
                }
            ]
        }
        urlopen_mock.return_value = io.BytesIO(json.dumps(response_body).encode("utf-8"))
        client = GeminiClient("secret-api-key")

        result = client.complete_json("gemini-3.5-flash-lite", "system", "lesson")

        request = urlopen_mock.call_args.args[0]
        request_body = json.loads(request.data)
        self.assertIn(
            "/models/gemini-3.5-flash-lite:generateContent",
            request.full_url,
        )
        self.assertEqual(request.get_header("X-goog-api-key"), "secret-api-key")
        self.assertEqual(
            request_body["generationConfig"]["responseMimeType"],
            "application/json",
        )
        self.assertEqual(result, {"notes": ["A Gemini note"]})


class PDFTutorSettingsTests(unittest.TestCase):
    def test_revision_queue_contains_only_first_attempt_mistakes(self):
        lesson = {
            "topics": [
                {
                    "title": "Topic",
                    "quiz": [
                        {"question": "Already correct"},
                        {"question": "Needs revision"},
                    ],
                }
            ],
            "answers": {
                "0-0": {"correct": True},
                "0-1": {"correct": False},
            },
        }

        missed = _missed_questions(lesson)

        self.assertEqual(len(missed), 1)
        self.assertEqual(missed[0][0], "0-1")
        self.assertEqual(missed[0][2]["question"], "Needs revision")

    def test_setting_reads_streamlit_secrets_when_environment_is_empty(self):
        with patch.dict(os.environ, {"STUDYQUEST_TEST_KEY": ""}):
            with patch("pdf_tutor.st") as streamlit_mock:
                streamlit_mock.secrets.get.return_value = " local-secret "

                value = _setting("STUDYQUEST_TEST_KEY")

        self.assertEqual(value, "local-secret")

    def test_setting_uses_default_when_no_environment_or_secrets_file_exists(self):
        with patch.dict(os.environ, {"STUDYQUEST_TEST_KEY": ""}):
            with patch("pdf_tutor.st") as streamlit_mock:
                streamlit_mock.secrets.get.side_effect = StreamlitSecretNotFoundError(
                    "No secrets file"
                )

                value = _setting("STUDYQUEST_TEST_KEY", "fallback")

        self.assertEqual(value, "fallback")

    def test_lesson_change_is_committed_only_after_storage_confirms_it(self):
        lesson = {"document_id": "doc-1", "answers": {}}
        updated_lesson = {
            "document_id": "doc-1",
            "answers": {"0-1": {"correct": False}},
        }
        store = Mock()

        committed = _commit_lesson(lesson, updated_lesson, store)

        self.assertTrue(committed)
        store.save_lesson.assert_called_once_with("doc-1", updated_lesson)
        self.assertEqual(lesson, updated_lesson)

    def test_failed_storage_does_not_apply_unpersisted_lesson_change(self):
        lesson = {"document_id": "doc-1", "answers": {}}
        updated_lesson = {
            "document_id": "doc-1",
            "answers": {"0-1": {"correct": False}},
        }
        store = Mock()
        store.save_lesson.side_effect = SupabaseError("offline")

        with patch("pdf_tutor.st.error"):
            committed = _commit_lesson(lesson, updated_lesson, store)

        self.assertFalse(committed)
        self.assertEqual(lesson, {"document_id": "doc-1", "answers": {}})


class StudyEngineV2Tests(unittest.TestCase):
    def test_guide_generation_preserves_theorems_and_worked_examples(self):
        payload = valid_guide_payload()
        payload["topics"][0]["detailed_summary"] = "Plants turn light into sugar."
        payload["topics"][0]["theorems"] = [
            {
                "name": "Photosynthesis Equation",
                "statement": "Carbon dioxide and water produce glucose and oxygen.",
                "formula_latex": "6CO_2 + 6H_2O \\rightarrow C_6H_{12}O_6 + 6O_2",
                "intuition": "Sunlight powers the bond rearrangement.",
            }
        ]
        payload["topics"][0]["worked_examples"] = [
            {
                "problem": "How many CO2 molecules form one glucose molecule?",
                "steps": ["Check the balanced equation.", "Coefficient of CO2 is 6."],
                "final_answer": "6 molecules",
            }
        ]
        client = FakeClient(json.dumps(payload))

        guide = generate_study_guide(client, "test-model", "[Page 1]\nPhotosynthesis.")

        topic = guide["topics"][0]
        self.assertEqual(topic["detailed_summary"], "Plants turn light into sugar.")
        self.assertEqual(topic["theorems"][0]["name"], "Photosynthesis Equation")
        self.assertEqual(topic["worked_examples"][0]["final_answer"], "6 molecules")

    def test_answer_pdf_question_uses_relevant_chunks(self):
        from study_engine import answer_pdf_question

        client = FakeClient(json.dumps({"answer": "Eigenvalues satisfy det(A - λI) = 0 [Page 2]."}))
        answer = answer_pdf_question(
            client,
            "test-model",
            "How do I find eigenvalues?",
            source_text="[Page 2]\nSolve det(A - lambda I) = 0 for eigenvalues.",
        )

        self.assertIn("det(A", answer)

    def test_generate_cram_kit_validates_all_sections(self):
        from study_engine import generate_cram_kit

        cram_payload = {
            "headline": "6-Hour Linear Algebra Survival",
            "time_plan": [{"slot": "Hour 1-2", "focus": "Eigenvalues", "goal": "Solve 3x3 cases"}],
            "high_yield_notes": [
                {
                    "topic": "Eigenvalues",
                    "simple_summary": "Numbers that tell you how much an eigenvector stretches.",
                    "memory_hook": "Av = lambda v",
                }
            ],
            "formula_sheet": [
                {
                    "name": "Characteristic Equation",
                    "formula_latex": "\\det(A - \\lambda I) = 0",
                    "when_to_use": "First step in every eigenvalue problem.",
                }
            ],
            "likely_questions": [
                {
                    "question": "Find eigenvalues of [[2,0],[0,3]].",
                    "simple_answer": "Diagonal matrix eigenvalues are 2 and 3.",
                    "exam_tip": "Shortcut works for any triangular matrix.",
                }
            ],
            "rapid_quiz": [
                {
                    "question": "What are the eigenvalues of a diagonal matrix?",
                    "choices": ["Diagonal entries", "Zero", "Trace only", "Determinant only"],
                    "answer_index": 0,
                    "explanation": "det(D - λI) factors along the diagonal.",
                    "memory_trick": "Read straight down the main diagonal.",
                }
            ],
        }
        client = FakeClient(json.dumps(cram_payload))

        kit = generate_cram_kit(client, "test-model", "[Page 1]\nDiagonal matrices.", hours_left=6)

        self.assertEqual(kit["hours_left"], 6)
        self.assertEqual(len(kit["rapid_quiz"]), 1)
        self.assertEqual(kit["formula_sheet"][0]["name"], "Characteristic Equation")

    def test_fallback_client_switches_provider_on_error(self):
        from study_engine import FallbackModelClient, ModelServiceError

        failing = Mock()
        failing.complete_json.side_effect = ModelServiceError("quota")
        backup = FakeClient(json.dumps({"ok": True}))
        client = FallbackModelClient([(failing, "m1"), (backup, "m2")])

        result = client.complete_json("m1", "sys", "usr")

        self.assertEqual(result, {"ok": True})


if __name__ == "__main__":
    unittest.main()
