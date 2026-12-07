import asyncio
from datetime import datetime, timezone
from io import BytesIO
from uuid import UUID, uuid4
from xml.sax.saxutils import escape
from zipfile import ZipFile

import httpx
import pytest

from app import main


PROJECT_ID = UUID("15814898-4307-4539-b713-dda1c17be463")


def structured_docx():
    def row(values):
        cells = "".join(
            "<w:tc><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:tc>".format(
                escape(value)
            )
            for value in values
        )
        return f"<w:tr>{cells}</w:tr>"

    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body><w:tbl>'
        f'{row(["متن مصاحبه", "مفاهیم معنادار", "کد"])}'
        f'{row(["شاهد واقعی از متن مصاحبه", "مفهوم استخراج‌شده", "کد تازه"])}'
        "</w:tbl><w:sectPr/></w:body></w:document>"
    )
    document = BytesIO()
    with ZipFile(document, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return document.getvalue()


class Result:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class UploadDatabase:
    def __init__(self):
        self.project = {"id": PROJECT_ID, "status": "active"}
        self.interviews = [
            {
                "id": uuid4(),
                "project_id": PROJECT_ID,
                "interview_code": f"INT-{number:03d}",
                "title": f"مصاحبه {number}",
                "metadata": None,
                "created_at": datetime.now(timezone.utc),
            }
            for number in range(1, 14)
        ]
        self.passages = []
        self.concepts = []
        self.codes = {}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=()):
        normalized = " ".join(query.split())
        if normalized.startswith("SELECT * FROM research_projects"):
            return Result(self.project)
        if normalized.startswith("SELECT pg_advisory_xact_lock"):
            return Result()
        if normalized.startswith("SELECT id FROM interviews"):
            code, file_hash = params[1:]
            duplicate = next(
                (
                    interview
                    for interview in self.interviews
                    if interview["project_id"] == params[0]
                    and (
                        interview["interview_code"] == code
                        or (interview["metadata"] or {}).get("sha256") == file_hash
                    )
                ),
                None,
            )
            return Result(duplicate)
        if normalized.startswith("INSERT INTO interviews"):
            metadata = params[3].obj
            interview = {
                "id": uuid4(),
                "project_id": params[0],
                "interview_code": params[1],
                "title": params[2],
                "metadata": metadata,
                "created_at": datetime.now(timezone.utc),
            }
            self.interviews.append(interview)
            return Result(interview)
        if normalized.startswith("INSERT INTO source_passages"):
            passage = {
                "id": uuid4(),
                "project_id": params[0],
                "interview_id": params[1],
                "source_key": params[2],
                "passage_text": params[3],
                "sequence_no": params[4],
                "metadata": params[5].obj,
            }
            self.passages.append(passage)
            return Result({"id": passage["id"]})
        if normalized.startswith("INSERT INTO meaningful_concepts"):
            concept = {
                "id": uuid4(),
                "project_id": params[0],
                "interview_id": params[1],
                "source_key": params[2],
                "concept_text": params[3],
                "sequence_no": params[4],
            }
            self.concepts.append(concept)
            return Result({"id": concept["id"]})
        if normalized.startswith("INSERT INTO initial_codes"):
            code_id = self.codes.setdefault(params[1], uuid4())
            return Result({"id": code_id})
        if normalized.startswith("SELECT * FROM interviews"):
            return Result(rows=self.interviews)
        if normalized.startswith("SELECT id, interview_code, title, metadata, created_at"):
            interview_id = params[0]
            row = next(
                (item for item in self.interviews if item["id"] == interview_id),
                None,
            )
            return Result(row)
        if normalized.startswith("SELECT id, source_key, passage_text"):
            interview_id = params[1]
            return Result(
                rows=[
                    {
                        "id": item["id"],
                        "source_key": item["source_key"],
                        "passage_text": item["passage_text"],
                        "sequence_no": item["sequence_no"],
                        "metadata": item["metadata"],
                    }
                    for item in self.passages
                    if item["interview_id"] == interview_id
                ]
            )
        if normalized.startswith("SELECT c.id"):
            return Result(rows=[])
        return Result()


@pytest.fixture
def upload_database(monkeypatch, tmp_path):
    database = UploadDatabase()
    monkeypatch.setattr(main, "get_db", lambda: database)
    monkeypatch.setenv("INTERVIEW_STORAGE_DIR", str(tmp_path))
    return database


async def client_for_app():
    transport = httpx.ASGITransport(app=main.app)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


def test_uploads_structured_docx_and_exposes_passages(
    upload_database, tmp_path
):
    async def scenario():
        filename = "مصاحبه شماره ۱۴.docx"
        content = structured_docx()

        async with await client_for_app() as client:
            upload_response = await client.post(
                f"/projects/{PROJECT_ID}/interviews",
                files={
                    "file": (
                        filename,
                        content,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )

            assert upload_response.status_code == 201
            interview = upload_response.json()
            assert interview["interview_code"] == "INT-014"
            assert interview["metadata"]["filename"] == filename

            interview_response = await client.get(
                f"/projects/{PROJECT_ID}/interviews"
            )
            detail_response = await client.get(
                f"/projects/{PROJECT_ID}/interviews/{interview['id']}/analysis-input"
            )

        assert interview_response.status_code == 200
        assert len(interview_response.json()) == 14
        assert [item["id"] for item in interview_response.json()[:13]] == [
            str(item["id"]) for item in upload_database.interviews[:13]
        ]
        assert detail_response.status_code == 200
        assert detail_response.json()["passages"][0]["passage_text"] == (
            "شاهد واقعی از متن مصاحبه"
        )
        assert len(upload_database.concepts) == 1
        assert len(upload_database.codes) == 1
        assert len(list((tmp_path / str(PROJECT_ID)).glob("*.docx"))) == 1

    asyncio.run(scenario())


def test_upload_rejects_empty_unsupported_and_duplicate_files(
    upload_database, tmp_path
):
    async def scenario():
        async with await client_for_app() as client:
            empty_response = await client.post(
                f"/projects/{PROJECT_ID}/interviews",
                files={"file": ("empty.docx", b"", "application/octet-stream")},
            )
            unsupported_response = await client.post(
                f"/projects/{PROJECT_ID}/interviews",
                files={"file": ("notes.txt", b"not supported", "text/plain")},
            )
            first_response = await client.post(
                f"/projects/{PROJECT_ID}/interviews",
                files={
                    "file": (
                        "مصاحبه شماره ۱۴.docx",
                        structured_docx(),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )
            duplicate_response = await client.post(
                f"/projects/{PROJECT_ID}/interviews",
                files={
                    "file": (
                        "مصاحبه شماره ۱۴.docx",
                        structured_docx(),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )

        assert empty_response.status_code == 400
        assert unsupported_response.status_code == 415
        assert first_response.status_code == 201
        assert duplicate_response.status_code == 409
        assert len(upload_database.interviews) == 14
        assert len(list((tmp_path / str(PROJECT_ID)).glob("*.docx"))) == 1

    asyncio.run(scenario())


def test_upload_reports_storage_failure_without_creating_interview(
    upload_database, monkeypatch, tmp_path
):
    unavailable_storage = tmp_path / "not-a-directory"
    unavailable_storage.write_text("block storage directory creation")
    monkeypatch.setenv("INTERVIEW_STORAGE_DIR", str(unavailable_storage))

    async def scenario():
        async with await client_for_app() as client:
            response = await client.post(
                f"/projects/{PROJECT_ID}/interviews",
                files={
                    "file": (
                        "مصاحبه شماره ۱۴.docx",
                        structured_docx(),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )
        assert response.status_code == 500
        assert "ذخیره فایل" in response.json()["detail"]

    asyncio.run(scenario())
    assert len(upload_database.interviews) == 13
