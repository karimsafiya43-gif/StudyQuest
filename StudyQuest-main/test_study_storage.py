import unittest
from unittest.mock import patch

from study_storage import (
    MAX_PDF_BYTES,
    UNCLASSIFIED_SUBJECT,
    SupabaseError,
    SupabaseStore,
    _account_request_error,
)


class SupabaseStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = SupabaseStore(
            "https://studyquest.supabase.co",
            "anon-key",
            {
                "access_token": "user-token",
                "refresh_token": "refresh-token",
                "user": {"id": "user-123"},
            },
        )

    def test_add_document_uploads_to_the_calling_users_private_folder(self):
        requests = []

        def fake_request(method, endpoint, body=None, **kwargs):
            requests.append((method, endpoint, body, kwargs))
            if endpoint.startswith("/rest/v1/study_documents"):
                return [
                    {
                        "id": "document-123",
                        "filename": "biology.pdf",
                        "storage_path": "user-123/document-123.pdf",
                    }
                ]
            return None

        with patch.object(self.store, "_request", side_effect=fake_request):
            document = self.store.add_document(
                "biology.pdf",
                b"%PDF sample",
                "Molecular biology",
                "Cell membranes",
            )

        self.assertEqual(document["id"], "document-123")
        self.assertIn(
            "/storage/v1/object/study-library/user-123/",
            requests[0][1],
        )
        self.assertEqual(requests[0][0], "POST")
        self.assertEqual(requests[1][2]["user_id"], "user-123")
        self.assertTrue(requests[1][2]["storage_path"].startswith("user-123/"))
        self.assertEqual(requests[1][2]["subject"], "Molecular biology")
        self.assertEqual(requests[1][2]["topic_name"], "Cell membranes")

    def test_add_document_rejects_non_pdf_and_oversized_uploads(self):
        with self.assertRaises(SupabaseError):
            self.store.add_document("notes.txt", b"not a pdf")

        with self.assertRaises(SupabaseError):
            self.store.add_document("large.pdf", bytes(MAX_PDF_BYTES + 1))

    def test_account_errors_use_clear_nontechnical_messages(self):
        self.assertEqual(
            _account_request_error(400, "Invalid login credentials"),
            "That email and password don't match. Please try again.",
        )
        message = _account_request_error(500, "Supabase internal error")
        self.assertNotIn("Supabase", message)
        self.assertIn("temporarily unavailable", message)

    def test_sign_up_saves_display_name_as_private_user_metadata(self):
        with patch.object(self.store, "_request", return_value={}) as request:
            self.store.sign_up("learner@example.com", "password123", "Star Learner")

        self.assertEqual(
            request.call_args.args[2],
            {
                "email": "learner@example.com",
                "password": "password123",
                "data": {"display_name": "Star Learner"},
            },
        )
        self.assertFalse(request.call_args.kwargs["authenticated"])

    def test_profile_is_created_and_loaded_for_the_signed_in_user(self):
        saved = {
            "display_name": "Star Learner",
            "created_at": "2026-01-01T00:00:00Z",
        }
        with patch.object(
            self.store,
            "_request",
            side_effect=[[], [saved]],
        ) as request:
            self.assertIsNone(self.store.get_profile())
            profile = self.store.save_profile("  Star Learner  ")

        self.assertEqual(profile, saved)
        self.assertIn("user_id=eq.user-123", request.call_args_list[0].args[1])
        self.assertEqual(
            request.call_args_list[1].args[2],
            {"user_id": "user-123", "display_name": "Star Learner"},
        )
        self.assertIn(
            "resolution=merge-duplicates",
            request.call_args_list[1].kwargs["extra_headers"]["Prefer"],
        )

    def test_profile_rejects_invalid_display_names(self):
        for invalid_name in (" ", "x", "a" * 25):
            with self.subTest(display_name=invalid_name):
                with self.assertRaisesRegex(SupabaseError, "Display names"):
                    self.store.save_profile(invalid_name)

    def test_save_lesson_updates_the_document_and_requires_confirmation(self):
        lesson = {"answers": {"0-1": {"correct": False}}, "revision_answers": {}}
        with patch.object(self.store, "_request", return_value=[{"id": "doc-1"}]) as req:
            self.store.save_lesson("doc-1", lesson)

        self.assertEqual(req.call_args.args[0], "PATCH")
        self.assertEqual(
            req.call_args.args[2],
            {
                "lesson": lesson,
                "subject": UNCLASSIFIED_SUBJECT,
                "topic_name": "",
            },
        )

        with patch.object(self.store, "_request", return_value=[]):
            with self.assertRaises(SupabaseError):
                self.store.save_lesson("doc-1", lesson)

    def test_notebook_notes_are_saved_to_the_private_document(self):
        with patch.object(self.store, "_request", return_value=[{"id": "doc-1"}]) as request:
            self.store.save_notebook_notes("doc-1", "Remember this idea.")

        self.assertEqual(request.call_args.args[0], "PATCH")
        self.assertIn("id=eq.doc-1", request.call_args.args[1])
        self.assertEqual(request.call_args.args[2], {"notes": "Remember this idea."})

    def test_notebook_highlights_are_validated_and_saved(self):
        highlights = [
            {"id": "highlight-1", "text": "Important idea", "color": "sage"}
        ]
        with patch.object(self.store, "_request", return_value=[{"id": "doc-1"}]) as request:
            self.store.save_notebook_highlights("doc-1", highlights)

        self.assertEqual(
            request.call_args.args[2],
            {"highlights": highlights},
        )
        with self.assertRaisesRegex(SupabaseError, "highlights couldn't be saved"):
            self.store.save_notebook_highlights(
                "doc-1",
                [{"id": "x", "text": "Invalid color", "color": "blue"}],
            )
        with self.assertRaisesRegex(SupabaseError, "highlights couldn't be saved"):
            self.store.save_notebook_highlights(
                "doc-1",
                [
                    {
                        "id": "x",
                        "text": "Important idea",
                        "color": "sage",
                        "page": 2,
                        "start": -1,
                        "end": 5,
                    }
                ],
            )

    def test_legacy_notebook_highlight_keeps_page_and_text_offsets(self):
        highlight = {
            "id": "highlight-1",
            "text": "Important idea",
            "color": "lavender",
            "page": 3,
            "start": 10,
            "end": 24,
        }
        with patch.object(self.store, "_request", return_value=[{"id": "doc-1"}]) as request:
            self.store.save_notebook_highlights("doc-1", [highlight])

        self.assertEqual(request.call_args.args[2], {"highlights": [highlight]})

    def test_notebook_brush_strokes_are_saved_with_normalized_page_points(self):
        stroke = {
            "id": "stroke-1",
            "kind": "brush",
            "page": 2,
            "color": "sunshine",
            "width": 0.024,
            "points": [[0.1, 0.2], [0.4, 0.5]],
        }
        with patch.object(self.store, "_request", return_value=[{"id": "doc-1"}]) as request:
            self.store.save_notebook_highlights("doc-1", [stroke])

        self.assertEqual(request.call_args.args[2], {"highlights": [stroke]})

        invalid_stroke = {**stroke, "points": [[1.1, 0.2]]}
        with self.assertRaisesRegex(SupabaseError, "highlights couldn't be saved"):
            self.store.save_notebook_highlights("doc-1", [invalid_stroke])

    def test_update_metadata_updates_subject_topic_and_saved_lesson(self):
        lesson = {"title": "Biology", "topic_name": ""}
        document = {"id": "doc-1", "lesson": lesson}
        with (
            patch.object(self.store, "get_document", return_value=document),
            patch.object(
                self.store,
                "_request",
                return_value=[{"id": "doc-1"}],
            ) as request,
        ):
            self.store.update_metadata("doc-1", "Life science", "Cells")

        self.assertEqual(
            request.call_args.args[2],
            {
                "subject": "Life science",
                "topic_name": "Cells",
                "lesson": {
                    "title": "Biology",
                    "subject": "Life science",
                    "topic_name": "Cells",
                },
            },
        )

    def test_create_competition_sends_questions_with_topic_context(self):
        question = {
            "topic_index": 0,
            "question": "What changes if light is reduced?",
            "choices": ["Less sugar", "More sugar", "More soil", "More sound"],
            "answer_index": 0,
            "explanation": "Light supplies energy for sugar production.",
        }
        with patch.object(
            self.store,
            "_request",
            return_value={"id": "room-1", "invite_code": "ABCDEF123456"},
        ) as request:
            room = self.store.create_competition(
                "Biology battle",
                "Biology",
                "Photosynthesis",
                "Karim",
                [question],
                [{"title": "Photosynthesis"}],
            )

        self.assertEqual(room["id"], "room-1")
        self.assertEqual(room["invite_code"], "ABCDEF123456")
        self.assertEqual(
            request.call_args.args[2]["p_questions"][0]["topic_title"],
            "Photosynthesis",
        )

    def test_join_competition_requires_full_invite_code(self):
        with self.assertRaisesRegex(SupabaseError, "12-character"):
            self.store.join_competition("ABC123", "Karim")

    def test_submit_competition_answer_uses_server_rpc(self):
        result = {
            "correct": True,
            "answer_index": 1,
            "explanation": "A correct explanation.",
            "score": 10,
        }
        with patch.object(self.store, "_request", return_value=result) as request:
            response = self.store.submit_competition_answer("room-1", 0, 1)

        self.assertEqual(response, result)
        self.assertEqual(
            request.call_args.args[1],
            "/rest/v1/rpc/submit_study_competition_answer",
        )

    def test_list_global_leaderboard_uses_authenticated_rpc(self):
        rows = [
            {
                "rank": 1,
                "display_name": "ADVENTURER-A1B2C3",
                "total_xp": 250,
                "is_you": False,
            },
            {"rank": 8, "display_name": "YOU", "total_xp": 80, "is_you": True},
        ]
        with patch.object(self.store, "_request", return_value=rows) as request:
            result = self.store.list_global_leaderboard(500)

        self.assertEqual(result, rows)
        self.assertEqual(
            request.call_args.args[:3],
            (
                "POST",
                "/rest/v1/rpc/list_study_global_leaderboard",
                {"p_limit": 100},
            ),
        )

    def test_list_global_leaderboard_requires_sign_in_and_valid_rows(self):
        anonymous_store = SupabaseStore(
            "https://studyquest.supabase.co",
            "anon-key",
            {"access_token": "user-token"},
        )
        with self.assertRaisesRegex(SupabaseError, "Sign in"):
            anonymous_store.list_global_leaderboard()

        with patch.object(self.store, "_request", return_value=[{"rank": 0}]):
            with self.assertRaisesRegex(SupabaseError, "leaderboard couldn't be loaded"):
                self.store.list_global_leaderboard()
