"""Private Supabase authentication and storage for StudyQuest."""

from __future__ import annotations

import json
import os
import uuid
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_DISPLAY_NAME_LENGTH = 24
MAX_SUBJECT_NAME_LENGTH = 100
MAX_TOPIC_NAME_LENGTH = 200
MAX_LEADERBOARD_RESULTS = 100
NOTE_HIGHLIGHT_COLORS = frozenset({"sunshine", "rose", "sage", "lavender"})
MAX_NOTE_HIGHLIGHTS = 500
MAX_NOTE_HIGHLIGHT_LENGTH = 10_000
MAX_BRUSH_POINTS_PER_STROKE = 2_000
MAX_TOTAL_BRUSH_POINTS = 100_000
STORAGE_BUCKET = "study-library"
UNCLASSIFIED_SUBJECT = "Unclassified"


class SupabaseError(RuntimeError):
    """Raised when authentication or private storage fails."""


def _library_labels(subject: str, topic_name: str) -> tuple[str, str]:
    subject = subject.strip()
    topic_name = topic_name.strip()
    if not subject:
        raise SupabaseError("Enter a subject name or choose Unclassified.")
    if len(subject) > MAX_SUBJECT_NAME_LENGTH:
        raise SupabaseError(
            f"Subject names must be {MAX_SUBJECT_NAME_LENGTH} characters or fewer."
        )
    if len(topic_name) > MAX_TOPIC_NAME_LENGTH:
        raise SupabaseError(
            f"Topic names must be {MAX_TOPIC_NAME_LENGTH} characters or fewer."
        )
    return subject, topic_name


def _profile_display_name(display_name: str) -> str:
    display_name = display_name.strip()
    if not 2 <= len(display_name) <= MAX_DISPLAY_NAME_LENGTH:
        raise SupabaseError(
            f"Display names must be 2 to {MAX_DISPLAY_NAME_LENGTH} characters."
        )
    return display_name


def _account_request_error(status_code: int, detail: str) -> str:
    detail = detail.casefold()
    if "invalid login credentials" in detail:
        return "That email and password don't match. Please try again."
    if "email not confirmed" in detail or "email not verified" in detail:
        return "Please confirm your email before signing in."
    if "user already registered" in detail or "already been registered" in detail:
        return "An account with that email already exists. Try signing in instead."
    if "invalid email" in detail:
        return "Enter a valid email address and try again."
    if "password" in detail and ("weak" in detail or "least" in detail):
        return "Choose a stronger password and try again."
    if status_code == 401:
        return "Your sign-in may have expired. Please sign in again."
    if status_code == 403:
        return "You don't have permission to do that. Please sign in again."
    if status_code == 404:
        return "That item is no longer available. Refresh the page and try again."
    if status_code == 429:
        return "Too many attempts. Please wait a moment and try again."
    if status_code >= 500:
        return "Account services are temporarily unavailable. Please try again shortly."
    return "We couldn't complete that action. Please try again."


def _setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if value:
        return value

    try:
        value = st.secrets.get(name, "")
    except StreamlitSecretNotFoundError:
        return ""
    return value.strip() if isinstance(value, str) else ""


class SupabaseStore:
    def __init__(
        self,
        project_url: str,
        anon_key: str,
        session: dict[str, Any] | None = None,
    ) -> None:
        self.project_url = project_url.rstrip("/")
        self.anon_key = anon_key
        self.session = session

    @classmethod
    def from_settings(
        cls, session: dict[str, Any] | None = None
    ) -> SupabaseStore | None:
        project_url = _setting("SUPABASE_URL")
        anon_key = _setting("SUPABASE_ANON_KEY")
        if not project_url and not anon_key:
            return None
        if not project_url or not anon_key:
            raise SupabaseError(
                "Account setup is incomplete. Add your project URL and public key "
                "to the app settings."
            )
        return cls(project_url, anon_key, session)

    def _request(
        self,
        method: str,
        endpoint: str,
        body: dict[str, Any] | bytes | None = None,
        *,
        content_type: str = "application/json",
        authenticated: bool = True,
        allow_refresh: bool = True,
        extra_headers: dict[str, str] | None = None,
    ) -> Any:
        headers = {"apikey": self.anon_key}
        access_token = (
            self.session.get("access_token")
            if authenticated and self.session
            else None
        )
        headers["Authorization"] = f"Bearer {access_token or self.anon_key}"
        if body is not None:
            headers["Content-Type"] = content_type
        if extra_headers:
            headers.update(extra_headers)

        if isinstance(body, bytes):
            payload = body
        elif body is not None:
            payload = json.dumps(body).encode("utf-8")
        else:
            payload = None

        request = Request(
            f"{self.project_url}{endpoint}",
            data=payload,
            headers=headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=30) as response:
                response_body = response.read()
        except HTTPError as exc:
            if (
                exc.code == 401
                and allow_refresh
                and self.session
                and self.session.get("refresh_token")
            ):
                self._refresh_session()
                return self._request(
                    method,
                    endpoint,
                    body,
                    content_type=content_type,
                    authenticated=authenticated,
                    allow_refresh=False,
                    extra_headers=extra_headers,
                )
            response_body = exc.read()
            try:
                details = json.loads(response_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                details = {}
            message = (
                details.get("msg")
                or details.get("message")
                or details.get("error_description")
                or details.get("error")
                or f"HTTP {exc.code}"
            )
            raise SupabaseError(
                _account_request_error(exc.code, str(message))
            ) from exc
        except URLError as exc:
            raise SupabaseError(
                "We couldn't connect to your account. Check your internet connection "
                "and try again."
            ) from exc

        if not response_body:
            return None
        try:
            return json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SupabaseError(
                "We received an unexpected response. Please try again."
            ) from exc

    def _refresh_session(self) -> None:
        if not self.session:
            raise SupabaseError("Your sign-in has expired. Please sign in again.")
        response = self._request(
            "POST",
            "/auth/v1/token?grant_type=refresh_token",
            {"refresh_token": self.session["refresh_token"]},
            authenticated=False,
            allow_refresh=False,
        )
        if not isinstance(response, dict) or not response.get("access_token"):
            raise SupabaseError("Your sign-in has expired. Please sign in again.")
        self.session.update(response)

    def sign_up(
        self, email: str, password: str, display_name: str
    ) -> dict[str, Any]:
        display_name = _profile_display_name(display_name)
        response = self._request(
            "POST",
            "/auth/v1/signup",
            {
                "email": email,
                "password": password,
                "data": {"display_name": display_name},
            },
            authenticated=False,
        )
        return response if isinstance(response, dict) else {}

    def sign_in(self, email: str, password: str) -> dict[str, Any]:
        response = self._request(
            "POST",
            "/auth/v1/token?grant_type=password",
            {"email": email, "password": password},
            authenticated=False,
        )
        if (
            not isinstance(response, dict)
            or not response.get("access_token")
            or not isinstance(response.get("user"), dict)
        ):
            raise SupabaseError("We couldn't start your session. Please try again.")
        return response

    def get_profile(self) -> dict[str, Any] | None:
        user = self.session.get("user") if self.session else None
        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            raise SupabaseError("Sign in to view your profile.")
        query = urlencode(
            {
                "user_id": f"eq.{user['id']}",
                "select": "display_name,created_at",
                "limit": 1,
            }
        )
        rows = self._request("GET", f"/rest/v1/study_profiles?{query}")
        if not isinstance(rows, list) or len(rows) > 1:
            raise SupabaseError("Your profile couldn't be loaded. Please try again.")
        if not rows:
            return None
        profile = rows[0]
        if (
            not isinstance(profile, dict)
            or not isinstance(profile.get("display_name"), str)
        ):
            raise SupabaseError("Your profile couldn't be loaded. Please try again.")
        return profile

    def save_profile(self, display_name: str) -> dict[str, Any]:
        user = self.session.get("user") if self.session else None
        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            raise SupabaseError("Sign in to save your profile.")
        display_name = _profile_display_name(display_name)
        rows = self._request(
            "POST",
            "/rest/v1/study_profiles?on_conflict=user_id&select=display_name,created_at",
            {
                "user_id": user["id"],
                "display_name": display_name,
            },
            extra_headers={
                "Prefer": "resolution=merge-duplicates,return=representation"
            },
        )
        if (
            not isinstance(rows, list)
            or not rows
            or not isinstance(rows[0], dict)
            or rows[0].get("display_name") != display_name
        ):
            raise SupabaseError("Your profile couldn't be saved. Please try again.")
        return rows[0]

    def add_document(
        self,
        filename: str,
        pdf_bytes: bytes,
        subject: str = UNCLASSIFIED_SUBJECT,
        topic_name: str = "",
    ) -> dict[str, Any]:
        if not filename.lower().endswith(".pdf"):
            raise SupabaseError("Only PDF files can be added to the Study Library.")
        if len(pdf_bytes) > MAX_PDF_BYTES:
            raise SupabaseError("PDFs must be 20 MB or smaller.")
        subject, topic_name = _library_labels(subject, topic_name)
        if not self.session or not isinstance(self.session.get("user"), dict):
            raise SupabaseError("Sign in to save a PDF to your private library.")

        user_id = self.session["user"]["id"]
        document_id = str(uuid.uuid4())
        storage_path = f"{user_id}/{document_id}.pdf"
        self._request(
            "POST",
            f"/storage/v1/object/{STORAGE_BUCKET}/{quote(storage_path, safe='/')}",
            pdf_bytes,
            content_type="application/pdf",
            extra_headers={"x-upsert": "false"},
        )
        rows = self._request(
            "POST",
            "/rest/v1/study_documents?select=id,filename,storage_path,subject,topic_name,lesson,notes,highlights,created_at",
            {
                "id": document_id,
                "user_id": user_id,
                "filename": filename,
                "storage_path": storage_path,
                "subject": subject,
                "topic_name": topic_name,
            },
            extra_headers={"Prefer": "return=representation"},
        )
        if not isinstance(rows, list) or not rows:
            raise SupabaseError("Your PDF couldn't be saved. Please try again.")
        return rows[0]

    def list_documents(self) -> list[dict[str, Any]]:
        query = urlencode(
            {
                "select": "id,filename,storage_path,subject,topic_name,lesson,notes,highlights,created_at",
                "order": "created_at.desc",
            }
        )
        rows = self._request(
            "GET", f"/rest/v1/study_documents?{query}"
        )
        if not isinstance(rows, list):
            raise SupabaseError("Your Study Library couldn't be loaded. Please try again.")
        return rows

    def list_global_leaderboard(
        self, limit: int = MAX_LEADERBOARD_RESULTS
    ) -> list[dict[str, Any]]:
        user = self.session.get("user") if self.session else None
        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            raise SupabaseError("Sign in to view the global leaderboard.")
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise SupabaseError("The leaderboard result limit is invalid.")
        limit = max(1, min(limit, MAX_LEADERBOARD_RESULTS))
        rows = self._request(
            "POST",
            "/rest/v1/rpc/list_study_global_leaderboard",
            {"p_limit": limit},
        )
        if not isinstance(rows, list) or any(
            not isinstance(row, dict)
            or isinstance(row.get("rank"), bool)
            or not isinstance(row.get("rank"), int)
            or row["rank"] < 1
            or not isinstance(row.get("display_name"), str)
            or isinstance(row.get("total_xp"), bool)
            or not isinstance(row.get("total_xp"), int)
            or row["total_xp"] < 0
            or not isinstance(row.get("is_you"), bool)
            for row in rows
        ):
            raise SupabaseError("The leaderboard couldn't be loaded. Please try again.")
        return rows

    def get_document(self, document_id: str) -> dict[str, Any] | None:
        query = urlencode(
            {
                "id": f"eq.{document_id}",
                "select": "id,filename,storage_path,subject,topic_name,lesson,notes,highlights,created_at",
            }
        )
        rows = self._request(
            "GET", f"/rest/v1/study_documents?{query}"
        )
        if not isinstance(rows, list):
            raise SupabaseError("This Study Library item couldn't be opened. Please try again.")
        return rows[0] if rows else None

    def download_document(self, document: dict[str, Any]) -> bytes:
        storage_path = document["storage_path"]
        request = Request(
            f"{self.project_url}/storage/v1/object/"
            f"{STORAGE_BUCKET}/{quote(storage_path, safe='/')}",
            headers={
                "apikey": self.anon_key,
                "Authorization": f"Bearer {self.session['access_token']}",
            },
            method="GET",
        )
        try:
            with urlopen(request, timeout=30) as response:
                return response.read()
        except HTTPError as exc:
            response_body = exc.read()
            try:
                details = json.loads(response_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                details = {}
            message = (
                details.get("message")
                or details.get("error")
                or f"HTTP {exc.code}"
            )
            raise SupabaseError(
                f"Your PDF couldn't be opened. {_account_request_error(exc.code, str(message))}"
            ) from exc
        except URLError as exc:
            raise SupabaseError(
                "We couldn't connect to your account. Check your internet connection "
                "and try again."
            ) from exc

    def save_lesson(
        self, document_id: str, lesson: dict[str, Any]
    ) -> None:
        query = urlencode({"id": f"eq.{document_id}", "select": "id"})
        rows = self._request(
            "PATCH",
            f"/rest/v1/study_documents?{query}",
            {
                "lesson": lesson,
                "subject": lesson.get("subject", UNCLASSIFIED_SUBJECT),
                "topic_name": lesson.get("topic_name", ""),
            },
            extra_headers={"Prefer": "return=representation"},
        )
        if not isinstance(rows, list) or not rows:
            raise SupabaseError(
                "Your lesson and progress couldn't be saved. Please try again."
            )

    def save_notebook_notes(self, document_id: str, notes: str) -> None:
        if not isinstance(notes, str):
            raise SupabaseError("Your notes couldn't be saved. Please try again.")
        query = urlencode({"id": f"eq.{document_id}", "select": "id"})
        rows = self._request(
            "PATCH",
            f"/rest/v1/study_documents?{query}",
            {"notes": notes},
            extra_headers={"Prefer": "return=representation"},
        )
        if not isinstance(rows, list) or not rows:
            raise SupabaseError("Your notes couldn't be saved. Please try again.")

    def save_notebook_highlights(
        self, document_id: str, highlights: list[dict[str, Any]]
    ) -> None:
        if not isinstance(highlights, list) or len(highlights) > MAX_NOTE_HIGHLIGHTS:
            raise SupabaseError("Your highlights couldn't be saved. Please try again.")
        total_brush_points = 0
        for item in highlights:
            if isinstance(item, dict) and item.get("kind") == "brush":
                points = item.get("points")
                width = item.get("width")
                if (
                    not isinstance(item.get("id"), str)
                    or not item["id"]
                    or len(item["id"]) > 128
                    or isinstance(item.get("page"), bool)
                    or not isinstance(item.get("page"), int)
                    or not 1 <= item["page"] <= 1000
                    or not isinstance(item.get("color"), str)
                    or item.get("color") not in NOTE_HIGHLIGHT_COLORS
                    or isinstance(width, bool)
                    or not isinstance(width, (int, float))
                    or not 0 < width <= 0.1
                    or not isinstance(points, list)
                    or not 1 <= len(points) <= MAX_BRUSH_POINTS_PER_STROKE
                    or any(
                        not isinstance(point, list)
                        or len(point) != 2
                        or any(
                            isinstance(value, bool)
                            or not isinstance(value, (int, float))
                            or not 0 <= value <= 1
                            for value in point
                        )
                        for point in points
                    )
                ):
                    raise SupabaseError(
                        "Your highlights couldn't be saved. Please try again."
                    )
                total_brush_points += len(points)
                if total_brush_points > MAX_TOTAL_BRUSH_POINTS:
                    raise SupabaseError(
                        "Your highlights couldn't be saved. Please try again."
                    )
                continue
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("id"), str)
                or not item["id"]
                or len(item["id"]) > 128
                or not isinstance(item.get("text"), str)
                or not item["text"].strip()
                or len(item["text"]) > MAX_NOTE_HIGHLIGHT_LENGTH
                or not isinstance(item.get("color"), str)
                or item.get("color") not in NOTE_HIGHLIGHT_COLORS
            ):
                raise SupabaseError(
                    "Your highlights couldn't be saved. Please try again."
                )
            has_position = any(
                field in item for field in ("page", "start", "end")
            )
            if has_position and (
                isinstance(item.get("page"), bool)
                or not isinstance(item.get("page"), int)
                or item["page"] < 1
                or isinstance(item.get("start"), bool)
                or not isinstance(item.get("start"), int)
                or item["start"] < 0
                or isinstance(item.get("end"), bool)
                or not isinstance(item.get("end"), int)
                or item["end"] <= item["start"]
            ):
                raise SupabaseError(
                    "Your highlights couldn't be saved. Please try again."
                )
        query = urlencode({"id": f"eq.{document_id}", "select": "id"})
        rows = self._request(
            "PATCH",
            f"/rest/v1/study_documents?{query}",
            {"highlights": highlights},
            extra_headers={"Prefer": "return=representation"},
        )
        if not isinstance(rows, list) or not rows:
            raise SupabaseError("Your highlights couldn't be saved. Please try again.")

    def update_metadata(
        self, document_id: str, subject: str, topic_name: str
    ) -> None:
        subject, topic_name = _library_labels(subject, topic_name)
        document = self.get_document(document_id)
        if document is None:
            raise SupabaseError("This PDF is no longer in your private library.")
        update: dict[str, Any] = {
            "subject": subject,
            "topic_name": topic_name,
        }
        lesson = document.get("lesson")
        if isinstance(lesson, dict):
            updated_lesson = dict(lesson)
            updated_lesson["subject"] = subject
            updated_lesson["topic_name"] = topic_name
            update["lesson"] = updated_lesson
        query = urlencode({"id": f"eq.{document_id}", "select": "id"})
        rows = self._request(
            "PATCH",
            f"/rest/v1/study_documents?{query}",
            update,
            extra_headers={"Prefer": "return=representation"},
        )
        if not isinstance(rows, list) or not rows:
            raise SupabaseError("Your study details couldn't be saved. Please try again.")

    def create_competition(
        self,
        title: str,
        subject: str,
        topic_name: str,
        nickname: str,
        questions: list[dict[str, Any]],
        topics: list[dict[str, Any]],
    ) -> dict[str, str]:
        payload_questions: list[dict[str, Any]] = []
        for question in questions:
            topic_index = question.get("topic_index")
            if (
                isinstance(topic_index, bool)
                or not isinstance(topic_index, int)
                or not 0 <= topic_index < len(topics)
            ):
                raise SupabaseError("The quest contains an invalid topic reference.")
            payload_questions.append(
                {
                    "topic_title": topics[topic_index]["title"],
                    "question": question["question"],
                    "choices": question["choices"],
                    "answer_index": question["answer_index"],
                    "explanation": question["explanation"],
                }
            )
        response = self._request(
            "POST",
            "/rest/v1/rpc/create_study_competition",
            {
                "p_title": title,
                "p_subject": subject,
                "p_topic_name": topic_name,
                "p_nickname": nickname,
                "p_questions": payload_questions,
            },
        )
        if (
            not isinstance(response, dict)
            or not isinstance(response.get("id"), str)
            or not isinstance(response.get("invite_code"), str)
        ):
            raise SupabaseError("Your challenge room couldn't be created. Please try again.")
        return {"id": response["id"], "invite_code": response["invite_code"]}

    def join_competition(self, invite_code: str, nickname: str) -> str:
        normalized_code = invite_code.strip().upper()
        if len(normalized_code) != 12:
            raise SupabaseError("Enter the full 12-character invite code.")
        response = self._request(
            "POST",
            "/rest/v1/rpc/join_study_competition",
            {
                "p_invite_code": normalized_code,
                "p_nickname": nickname,
            },
        )
        if not isinstance(response, str) or not response:
            raise SupabaseError("We couldn't open that challenge room. Check the invite code.")
        return response

    def list_my_competitions(self) -> list[dict[str, Any]]:
        user = self.session.get("user") if self.session else None
        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            raise SupabaseError("Sign in to view your friend competitions.")
        query = urlencode(
            {
                "select": (
                    "competition_id,nickname,score,answered_count,"
                    "study_competition_rooms(id,title,subject,topic_name,"
                    "invite_code,status,created_at)"
                ),
                "user_id": f"eq.{user['id']}",
                "order": "joined_at.desc",
            }
        )
        rows = self._request(
            "GET",
            f"/rest/v1/study_competition_members?{query}",
        )
        if not isinstance(rows, list):
            raise SupabaseError("Your challenge rooms couldn't be loaded. Please try again.")
        return rows

    def get_competition(self, competition_id: str) -> dict[str, Any] | None:
        query = urlencode(
            {
                "id": f"eq.{competition_id}",
                "select": "id,title,subject,topic_name,invite_code,status",
            }
        )
        rows = self._request(
            "GET",
            f"/rest/v1/study_competition_rooms?{query}",
        )
        if not isinstance(rows, list):
            raise SupabaseError("That challenge room couldn't be loaded. Please try again.")
        return rows[0] if rows else None

    def list_competition_questions(
        self, competition_id: str
    ) -> list[dict[str, Any]]:
        query = urlencode(
            {
                "competition_id": f"eq.{competition_id}",
                "select": "question_index,topic_title,question,choices",
                "order": "question_index.asc",
            }
        )
        rows = self._request(
            "GET",
            f"/rest/v1/study_competition_questions?{query}",
        )
        if not isinstance(rows, list):
            raise SupabaseError("The challenge questions couldn't be loaded. Please try again.")
        return rows

    def list_competition_members(
        self, competition_id: str
    ) -> list[dict[str, Any]]:
        query = urlencode(
            {
                "competition_id": f"eq.{competition_id}",
                "select": "user_id,nickname,score,answered_count,joined_at",
                "order": "score.desc,joined_at.asc",
            }
        )
        rows = self._request(
            "GET",
            f"/rest/v1/study_competition_members?{query}",
        )
        if not isinstance(rows, list):
            raise SupabaseError("The challenge leaderboard couldn't be loaded. Please try again.")
        return rows

    def list_my_competition_answers(
        self, competition_id: str
    ) -> dict[int, dict[str, Any]]:
        user = self.session.get("user") if self.session else None
        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            raise SupabaseError("Sign in to view your competition answers.")
        query = urlencode(
            {
                "competition_id": f"eq.{competition_id}",
                "user_id": f"eq.{user['id']}",
                "select": "question_index,selected_index,correct",
            }
        )
        rows = self._request(
            "GET",
            f"/rest/v1/study_competition_answers?{query}",
        )
        if not isinstance(rows, list):
            raise SupabaseError("Your answers couldn't be loaded. Please try again.")
        return {
            row["question_index"]: row
            for row in rows
            if isinstance(row, dict) and isinstance(row.get("question_index"), int)
        }

    def submit_competition_answer(
        self,
        competition_id: str,
        question_index: int,
        selected_index: int,
    ) -> dict[str, Any]:
        response = self._request(
            "POST",
            "/rest/v1/rpc/submit_study_competition_answer",
            {
                "p_competition_id": competition_id,
                "p_question_index": question_index,
                "p_selected_index": selected_index,
            },
        )
        if (
            not isinstance(response, dict)
            or not isinstance(response.get("correct"), bool)
            or not isinstance(response.get("score"), int)
        ):
            raise SupabaseError("Your answer couldn't be saved. Please try again.")
        return response

    def log_study_session(
        self,
        mode: str,
        minutes: int,
        document_id: str | None = None,
    ) -> dict[str, Any] | None:
        user = self.session.get("user") if self.session else None
        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            return None
        minutes = max(1, min(int(minutes), 720))
        payload: dict[str, Any] = {
            "user_id": user["id"],
            "mode": (mode.strip() or "Pomodoro")[:60],
            "minutes": minutes,
        }
        if document_id:
            payload["document_id"] = document_id
        try:
            rows = self._request(
                "POST",
                "/rest/v1/study_sessions?select=id,mode,minutes,document_id,created_at",
                payload,
                extra_headers={"Prefer": "return=representation"},
            )
            return rows[0] if isinstance(rows, list) and rows else None
        except SupabaseError:
            return None

    def list_study_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        user = self.session.get("user") if self.session else None
        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            return []
        query = urlencode(
            {
                "select": "id,mode,minutes,document_id,created_at",
                "order": "created_at.desc",
                "limit": max(1, min(int(limit), 200)),
            }
        )
        try:
            rows = self._request("GET", f"/rest/v1/study_sessions?{query}")
            return rows if isinstance(rows, list) else []
        except SupabaseError:
            return []
