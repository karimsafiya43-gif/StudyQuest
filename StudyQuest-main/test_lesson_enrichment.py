import json
import unittest
from urllib.parse import parse_qs, urlparse

from streamlit.testing.v1 import AppTest

from pdf_tutor import _build_flashcards
from study_engine import SUBJECT_CATEGORIES, generate_study_guide
from study_resources import (
    GENERAL_CHANNELS,
    SUBJECT_CHANNELS,
    build_video_suggestions,
    channels_for_subject,
    youtube_search_url,
)


class FakeClient:
    def __init__(self, payload):
        self.payload = payload
        self.user_prompts = []

    def complete_json(self, model, system_prompt, user_prompt):
        self.user_prompts.append(user_prompt)
        return json.loads(json.dumps(self.payload))


def enriched_payload():
    return {
        "document_title": "Plants",
        "subject": "Biology",
        "topics": [
            {
                "title": "Photosynthesis",
                "detailed_summary": "How plants turn light into food.",
                "sections": [{"title": "Overview", "explanation": "Plants use light."}],
                "key_terms": [
                    {"term": "Chlorophyll", "definition": "The green pigment that absorbs light."},
                    {"term": "", "definition": "ignored: no term"},
                    "not a dict",
                ],
                "common_mistakes": ["Thinking plants eat soil.", "", 42],
                "key_takeaways": ["Light + CO2 + water -> sugar + oxygen."],
                "video_search_queries": ["photosynthesis explained", 7],
                "quiz": [
                    {
                        "question": "What absorbs light?",
                        "choices": ["Chlorophyll", "Soil", "Wind", "Sound"],
                        "answer_index": 0,
                        "section_index": 0,
                        "explanation": "Chlorophyll absorbs light.",
                    }
                ],
            }
        ],
    }


class VideoResourceTests(unittest.TestCase):
    def test_every_study_subject_has_curated_channels(self):
        missing = [
            subject
            for subject in SUBJECT_CATEGORIES
            if subject != "Other" and subject not in SUBJECT_CHANNELS
        ]
        self.assertEqual(missing, [])

    def test_unknown_subject_falls_back_to_general_channels(self):
        self.assertEqual(channels_for_subject("Other"), GENERAL_CHANNELS)

    def test_search_url_is_encoded_youtube_search(self):
        url = youtube_search_url("  sin & cos: unit circle ")
        parsed = urlparse(url)
        self.assertEqual(parsed.netloc, "www.youtube.com")
        self.assertEqual(parsed.path, "/results")
        self.assertEqual(parse_qs(parsed.query)["search_query"], ["sin & cos: unit circle"])

    def test_suggestions_combine_ai_queries_and_channel_searches(self):
        result = build_video_suggestions(
            "Physics", "Newton's laws", ["newton's laws explained", "NEWTON'S LAWS explained"]
        )
        self.assertEqual(len(result["searches"]), 1)  # case-insensitive de-duplication
        self.assertEqual(len(result["channels"]), 3)
        for item in result["searches"] + result["channels"]:
            self.assertTrue(item["url"].startswith("https://www.youtube.com/results?search_query="))
        self.assertIn("Newton", parse_qs(urlparse(result["channels"][0]["url"]).query)["search_query"][0])

    def test_missing_ai_queries_use_topic_title_fallback(self):
        result = build_video_suggestions("History", "The French Revolution", None)
        self.assertEqual(result["searches"][0]["label"], "The French Revolution explained")

    def test_bad_ai_queries_are_ignored_and_truncated(self):
        result = build_video_suggestions("Biology", "Cells", [None, 5, "x" * 500, "   "])
        self.assertEqual(len(result["searches"]), 1)
        self.assertLessEqual(len(result["searches"][0]["label"]), 120)


class EnrichedLessonTests(unittest.TestCase):
    def test_new_fields_are_validated_and_cleaned(self):
        guide = generate_study_guide(FakeClient(enriched_payload()), "m", "Plants use light.")
        topic = guide["topics"][0]
        self.assertEqual(
            topic["key_terms"],
            [{"term": "Chlorophyll", "definition": "The green pigment that absorbs light."}],
        )
        self.assertEqual(topic["common_mistakes"], ["Thinking plants eat soil."])
        self.assertEqual(topic["key_takeaways"], ["Light + CO2 + water -> sugar + oxygen."])
        self.assertEqual(topic["video_search_queries"], ["photosynthesis explained"])

    def test_model_can_omit_new_fields_without_failing(self):
        payload = enriched_payload()
        for field in ("key_terms", "common_mistakes", "key_takeaways", "video_search_queries"):
            del payload["topics"][0][field]
        topic = generate_study_guide(FakeClient(payload), "m", "text")["topics"][0]
        self.assertEqual(topic["key_terms"], [])
        self.assertEqual(topic["video_search_queries"], [])

    def test_prompt_asks_for_descriptive_explanations_and_videos(self):
        client = FakeClient(enriched_payload())
        generate_study_guide(client, "m", "text")
        prompt = client.user_prompts[0]
        for expected in ("120-250 words", "key_terms", "common_mistakes", "video_search_queries"):
            self.assertIn(expected, prompt)

    def test_flashcards_use_short_key_terms_when_available(self):
        topic = generate_study_guide(FakeClient(enriched_payload()), "m", "text")["topics"][0]
        cards = _build_flashcards({"topics": [topic]})
        self.assertTrue(any("Key term" in card["tag"] for card in cards))
        self.assertFalse(any("Concept" in card["tag"] for card in cards))

    def test_old_saved_lessons_still_make_flashcards(self):
        old_topic = {
            "title": "Cells",
            "sections": [{"title": "Basics", "explanation": "Cells are units of life."}],
            "quiz": [],
        }
        cards = _build_flashcards({"topics": [old_topic]})
        self.assertEqual(cards[0]["front"], "Basics")


def _topic_page():
    import streamlit as st
    from pdf_tutor import _render_topic_details

    st.session_state.setdefault("ran", True)
    _render_topic_details(st.session_state["topic"], st.session_state["subject"])


class TopicRenderingTests(unittest.TestCase):
    def _render(self, topic, subject="Biology"):
        app = AppTest.from_function(_topic_page)
        app.session_state["topic"] = topic
        app.session_state["subject"] = subject
        app.run()
        self.assertFalse(app.exception, [e.message for e in app.exception])
        return app

    def test_ai_summary_is_html_escaped(self):
        topic = generate_study_guide(FakeClient(enriched_payload()), "m", "text")["topics"][0]
        topic["detailed_summary"] = '<img src=x onerror="alert(1)"><script>steal()</script>'
        app = self._render(topic)
        html_blocks = [m.value for m in app.markdown if "sq-callout" in m.value]
        self.assertEqual(len(html_blocks), 1)
        self.assertNotIn("<script>", html_blocks[0])
        self.assertNotIn("<img", html_blocks[0])
        self.assertIn("&lt;script&gt;", html_blocks[0])

    def test_enriched_topic_shows_all_study_aids_and_videos(self):
        topic = generate_study_guide(FakeClient(enriched_payload()), "m", "text")["topics"][0]
        text = "\n".join(m.value for m in self._render(topic).markdown)
        for heading in ("Learn it", "Key terms", "Common mistakes", "Remember this", "Watch & learn"):
            self.assertIn(heading, text)
        self.assertIn("youtube.com/results", text)
        self.assertIn("Amoeba+Sisters", text)

    def test_legacy_topic_without_new_fields_still_renders(self):
        legacy = {
            "title": "Cells",
            "sections": [{"title": "Basics", "explanation": "Cells are units of life."}],
            "quiz": [],
        }
        text = "\n".join(m.value for m in self._render(legacy, "Biology").markdown)
        self.assertIn("Basics", text)
        self.assertIn("Watch & learn", text)  # fallback search built from the topic title
        self.assertNotIn("Key terms", text)


if __name__ == "__main__":
    unittest.main()
