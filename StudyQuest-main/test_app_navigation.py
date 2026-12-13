import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from study_storage import SupabaseStore


class _HomeNavigationStore:
    session = {
        "access_token": "test-token",
        "user": {
            "id": "test-user",
            "user_metadata": {"display_name": "Learner"},
        },
    }

    def list_documents(self):
        return []

    def get_profile(self):
        return {"display_name": "Learner", "created_at": "2026-01-01"}

    def list_my_competitions(self):
        return []

    def list_global_leaderboard(self):
        return []


class HomeNavigationTests(unittest.TestCase):
    def test_shortcut_buttons_navigate_to_each_sidebar_page(self):
        icon_codepoints = (
            0x1F9ED,
            0x1F4DA,
            0x1F4D3,
            0x1F4D8,
            0x1F3C6,
            0x1F31F,
            0x1F464,
            0x1F4C8,
        )
        page_names = (
            "Quest board",
            "Study library",
            "Study notebook",
            "PDF Tutor",
            "Friend arena",
            "Global leaderboard",
            "My profile",
            "Progress",
        )
        app_path = str(Path(__file__).with_name("app.py"))

        for index, (icon_codepoint, page_name) in enumerate(
            zip(icon_codepoints, page_names)
        ):
            destination = f"{chr(icon_codepoint)}  {page_name}"
            with self.subTest(page=page_name):
                app = AppTest.from_file(app_path, default_timeout=30)
                app.session_state["supabase_auth"] = _HomeNavigationStore.session
                app.session_state["study_profile"] = {"display_name": "Learner"}
                app.session_state["navigation"] = f"{chr(0x1F3E0)}  Home"

                with patch.object(
                    SupabaseStore,
                    "from_settings",
                    return_value=_HomeNavigationStore(),
                ):
                    app.run()
                    self.assertFalse(
                        app.exception,
                        [item.message for item in app.exception],
                    )
                    app.button(key=f"home-nav-{index}").click().run()

                self.assertFalse(
                    app.exception,
                    [item.message for item in app.exception],
                )
                self.assertEqual(app.session_state["navigation"], destination)

    def test_leaderboard_markup_is_not_rendered_as_indented_code(self):
        app_path = str(Path(__file__).with_name("app.py"))
        app = AppTest.from_file(app_path, default_timeout=30)
        app.session_state["supabase_auth"] = _HomeNavigationStore.session
        app.session_state["study_profile"] = {"display_name": "Learner"}
        app.session_state["navigation"] = f"{chr(0x1F31F)}  Global leaderboard"

        with (
            patch.object(
                SupabaseStore,
                "from_settings",
                return_value=_HomeNavigationStore(),
            ),
            patch.object(
                _HomeNavigationStore,
                "list_global_leaderboard",
                return_value=[
                    {
                        "rank": 1,
                        "display_name": "Learner",
                        "total_xp": 0,
                        "is_you": True,
                    }
                ],
            ),
        ):
            app.run()

        self.assertFalse(app.exception, [item.message for item in app.exception])
        leaderboard_markdown = [
            str(element.value or "")
            for element in app.markdown
            if "Your standing" in str(element.value or "")
        ]
        self.assertEqual(len(leaderboard_markdown), 1)
        self.assertTrue(
            leaderboard_markdown[0].lstrip().startswith(
                '<div class="leaderboard-shell">'
            )
        )
        self.assertRegex(
            leaderboard_markdown[0],
            r'(?m)^<div class="leaderboard-row leaderboard-first leaderboard-you">',
        )

    def test_mood_worlds_one_night_cram_and_study_timer_render_cleanly(self):
        app_path = str(Path(__file__).with_name("app.py"))
        worlds = [
            "🌸 Aesthetic Pinteresty",
            "❄️ Wintery Cozy Formal",
            "🖤 Dark Strict Mode",
            "🎉 Light Mode Fun",
        ]
        for world in worlds:
            with self.subTest(world=world):
                app = AppTest.from_file(app_path, default_timeout=30)
                app.session_state["supabase_auth"] = _HomeNavigationStore.session
                app.session_state["study_profile"] = {"display_name": "Learner"}
                app.session_state["game_theme"] = world
                app.session_state["enable_study_timer"] = True
                app.session_state["navigation"] = "🦉  One-Night Cram"

                with patch.object(
                    SupabaseStore,
                    "from_settings",
                    return_value=_HomeNavigationStore(),
                ):
                    app.run()

                self.assertFalse(
                    app.exception,
                    [item.message for item in app.exception],
                )


if __name__ == "__main__":
    unittest.main()
