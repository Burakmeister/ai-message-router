"""Testy budowania wiadomości e-mail."""

from app.departments import Department
from app.mailer import MAX_SUBJECT_LENGTH, build_email


def test_headers_point_to_department_and_original_sender() -> None:
    email = build_email(
        request_id="req-1",
        mail_from="router@example.com",
        to=Department.HELP_DESK,
        reply_to="jan.nowak@example.com",
        subject="Awaria komputera",
        summary="Komputer nie działa.",
        original_message="Nie działa mi komputer",
    )

    assert email["To"] == "help-desk@example.com"
    assert email["Reply-To"] == "jan.nowak@example.com"
    assert email["From"] == "router@example.com"
    assert email["Subject"] == "Awaria komputera"
    assert email["X-Request-ID"] == "req-1"


def test_body_contains_summary_and_original_message() -> None:
    email = build_email(
        request_id="req-1",
        mail_from="router@example.com",
        to=Department.KADRY,
        reply_to="anna@example.com",
        subject="Urlop",
        summary="Wniosek o urlop.",
        original_message="Chciałbym zgłosić urlop na jutro",
    )

    body = email.get_content()
    assert "Wniosek o urlop." in body
    assert "Chciałbym zgłosić urlop na jutro" in body
    assert "anna@example.com" in body


def test_subject_from_model_is_sanitized() -> None:
    email = build_email(
        request_id="req-1",
        mail_from="router@example.com",
        to=Department.OTHER,
        reply_to="a@example.com",
        subject="Temat\r\nBcc: ktos@example.com " + "x" * 300,
        summary="s",
        original_message="m",
    )

    assert "\n" not in email["Subject"]
    assert len(email["Subject"]) <= MAX_SUBJECT_LENGTH
    assert email["Bcc"] is None


def test_empty_subject_gets_default() -> None:
    email = build_email(
        request_id="req-1",
        mail_from="router@example.com",
        to=Department.OTHER,
        reply_to="a@example.com",
        subject="   ",
        summary="s",
        original_message="m",
    )

    assert email["Subject"] == "Nowe zgłoszenie"
