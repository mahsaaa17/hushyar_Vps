import asyncio
import io
import json
import logging
import urllib.error

import httpx
import pytest
from cryptography.fernet import Fernet

from app import ai_service, main


class Result:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class SettingsDatabase:
    def __init__(self, row=None):
        self.row = row
        self.writes = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=()):
        normalized = " ".join(query.split())
        if normalized.startswith("SELECT provider, model, updated_at"):
            if not self.row:
                return Result()
            return Result({
                key: self.row.get(key)
                for key in ("provider", "model", "updated_at")
            })
        if normalized.startswith("SELECT encrypted_api_key"):
            return Result(
                {"encrypted_api_key": self.row["encrypted_api_key"]}
                if self.row
                else None
            )
        if normalized.startswith("SELECT provider, model, encrypted_api_key"):
            return Result(self.row)
        if normalized.startswith("INSERT INTO ai_settings"):
            self.row = {
                "provider": params[0],
                "model": params[1],
                "encrypted_api_key": params[2],
            }
            self.writes.append(("save", self.row.copy()))
            return Result()
        if normalized.startswith("DELETE FROM ai_settings"):
            self.row = None
            self.writes.append(("delete", None))
            return Result()
        raise AssertionError(f"Unexpected query: {normalized}")


def api_client():
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
    )


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


class FakeOpener:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.request = None
        self.timeout = None

    def open(self, request, timeout):
        self.request = request
        self.timeout = timeout
        if self.error:
            raise self.error
        return self.response


@pytest.mark.parametrize(
    ("provider", "endpoint", "model"),
    [
        (
            "groq",
            "https://api.groq.com/openai/v1/chat/completions",
            "openai/gpt-oss-120b",
        ),
        (
            "openai",
            "https://api.openai.com/v1/chat/completions",
            "gpt-4.1-mini",
        ),
    ],
)
def test_chat_uses_official_endpoint_and_bearer_auth(
    monkeypatch, provider, endpoint, model
):
    opener = FakeOpener(FakeResponse({
        "choices": [{
            "message": {"content": "OK"},
            "finish_reason": "stop",
        }],
        "usage": {"total_tokens": 2},
    }))
    monkeypatch.setattr(
        ai_service.urllib.request,
        "build_opener",
        lambda *_args: opener,
    )

    result = ai_service.chat(
        provider,
        model,
        "secret-provider-key",
        [{"role": "user", "content": "Reply OK"}],
        return_metadata=True,
    )

    assert opener.request.full_url == endpoint
    assert opener.request.get_header("Authorization") == "Bearer secret-provider-key"
    assert json.loads(opener.request.data)["model"] == model
    assert result["content"] == "OK"
    assert result["metadata"]["usage"]["total_tokens"] == 2


@pytest.mark.parametrize(
    ("status", "error_body", "category"),
    [
        (401, {"error": {"message": "invalid api key"}}, "authentication"),
        (400, {"error": {"code": "model_not_found"}}, "model"),
        (429, {"error": {"code": "insufficient_quota"}}, "quota"),
        (429, {"error": {"message": "rate limit"}}, "rate_limit"),
        (503, {"error": {"message": "unavailable"}}, "provider_unavailable"),
    ],
)
def test_provider_http_errors_are_classified_without_body_or_key_leaks(
    monkeypatch, status, error_body, category
):
    secret = "secret-provider-key"
    body = json.dumps(error_body).encode()
    error = urllib.error.HTTPError(
        "https://api.openai.com/v1/chat/completions",
        status,
        "provider error",
        {},
        io.BytesIO(body),
    )
    opener = FakeOpener(error=error)
    monkeypatch.setattr(
        ai_service.urllib.request,
        "build_opener",
        lambda *_args: opener,
    )

    with pytest.raises(ai_service.ProviderError) as raised:
        ai_service.chat(
            "openai",
            "gpt-4.1-mini",
            secret,
            [{"role": "user", "content": "Reply OK"}],
        )

    assert raised.value.category == category
    assert secret not in str(raised.value)
    assert "invalid api key" not in str(raised.value)


def test_provider_network_error_is_safe(monkeypatch):
    opener = FakeOpener(error=urllib.error.URLError("connection failed"))
    monkeypatch.setattr(
        ai_service.urllib.request,
        "build_opener",
        lambda *_args: opener,
    )
    with pytest.raises(ai_service.ProviderError, match="network"):
        ai_service.chat(
            "groq",
            "llama-3.3-70b-versatile",
            "secret-provider-key",
            [{"role": "user", "content": "Reply OK"}],
        )


def test_settings_are_global_encrypted_and_never_return_key(
    monkeypatch, caplog
):
    encryption_key = Fernet.generate_key()
    monkeypatch.setenv("AI_ENCRYPTION_KEY", encryption_key.decode())
    database = SettingsDatabase()
    monkeypatch.setattr(main, "get_db", lambda: database)
    secret = "test-provider-secret"

    async def scenario():
        async with api_client() as client:
            saved = await client.put(
                "/settings/ai",
                json={
                    "provider": "groq",
                    "model": "openai/gpt-oss-120b",
                    "api_key": secret,
                },
            )
            read = await client.get("/settings/ai")
        return saved, read

    caplog.set_level(logging.DEBUG)
    saved, read = asyncio.run(scenario())
    saved_body = saved.json()
    read_body = read.json()

    assert saved.status_code == 200
    assert read.status_code == 200
    assert saved_body["has_api_key"] is True
    assert read_body["provider"] == "groq"
    assert read_body["model"] == "openai/gpt-oss-120b"
    assert secret not in saved.text
    assert secret not in read.text
    assert secret not in caplog.text
    decrypted = Fernet(encryption_key).decrypt(
        database.row["encrypted_api_key"].encode()
    )
    assert decrypted.decode() == secret


def test_blank_update_preserves_saved_key_and_missing_encryption_rejects_new_key(
    monkeypatch,
):
    key = Fernet.generate_key()
    monkeypatch.setenv("AI_ENCRYPTION_KEY", key.decode())
    database = SettingsDatabase()
    monkeypatch.setattr(main, "get_db", lambda: database)

    async def scenario():
        async with api_client() as client:
            await client.put(
                "/settings/ai",
                json={"provider": "groq", "model": "model-a", "api_key": "keep-me"},
            )
            ciphertext = database.row["encrypted_api_key"]
            unchanged = await client.put(
                "/settings/ai",
                json={"provider": "openai", "model": "gpt-4.1-mini", "api_key": ""},
            )
            monkeypatch.delenv("AI_ENCRYPTION_KEY")
            missing_encryption = await client.put(
                "/settings/ai",
                json={
                    "provider": "openai",
                    "model": "gpt-4.1-mini",
                    "api_key": "new-secret",
                },
            )
        return ciphertext, unchanged, missing_encryption

    ciphertext, unchanged, missing_encryption = asyncio.run(scenario())
    assert unchanged.status_code == 200
    assert database.row["encrypted_api_key"] == ciphertext
    assert missing_encryption.status_code == 500
    assert "رمزنگاری" in missing_encryption.json()["detail"]
    assert "new-secret" not in missing_encryption.text


def test_connection_test_calls_provider_and_returns_no_response_or_key(
    monkeypatch,
):
    encryption_key = Fernet.generate_key()
    monkeypatch.setenv("AI_ENCRYPTION_KEY", encryption_key.decode())
    database = SettingsDatabase({
        "provider": "openai",
        "model": "gpt-4.1-mini",
        "encrypted_api_key": Fernet(encryption_key).encrypt(
            b"stored-secret"
        ).decode(),
    })
    monkeypatch.setattr(main, "get_db", lambda: database)
    calls = []

    def successful_chat(**kwargs):
        calls.append(kwargs)
        return "provider response must not be returned"

    monkeypatch.setattr(main, "chat", successful_chat)

    async def scenario():
        async with api_client() as client:
            return await client.post("/settings/ai/test", json={})

    response = asyncio.run(scenario())
    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "provider": "openai",
        "model": "gpt-4.1-mini",
    }
    assert calls[0]["api_key"] == "stored-secret"
    assert "stored-secret" not in response.text
    assert "provider response" not in response.text


def test_unsaved_key_can_be_tested_without_persisting_it(monkeypatch):
    database = SettingsDatabase()
    monkeypatch.setattr(main, "get_db", lambda: database)
    calls = []
    monkeypatch.setattr(
        main,
        "chat",
        lambda **kwargs: calls.append(kwargs) or "OK",
    )

    async def scenario():
        async with api_client() as client:
            return await client.post(
                "/settings/ai/test",
                json={
                    "provider": "groq",
                    "model": "llama-3.3-70b-versatile",
                    "api_key": "temporary-secret",
                },
            )

    response = asyncio.run(scenario())
    assert response.status_code == 200
    assert response.json()["success"] is True
    assert "temporary-secret" not in response.text
    assert database.row is None
    assert calls[0]["api_key"] == "temporary-secret"


def test_connection_failure_returns_persian_safe_message(monkeypatch):
    database = SettingsDatabase({
        "provider": "groq",
        "model": "openai/gpt-oss-120b",
        "encrypted_api_key": "encrypted",
    })
    monkeypatch.setattr(main, "get_db", lambda: database)
    monkeypatch.setattr(
        main,
        "get_ai_fernet",
        lambda: type("Decryptor", (), {"decrypt": lambda *_args: b"secret"})(),
    )
    monkeypatch.setattr(
        main,
        "chat",
        lambda **_kwargs: (_ for _ in ()).throw(
            ai_service.ProviderError("authentication", status=401)
        ),
    )

    async def scenario():
        async with api_client() as client:
            return await client.post("/settings/ai/test", json={})

    response = asyncio.run(scenario())
    assert response.status_code == 502
    assert "کلید API معتبر نیست" in response.json()["detail"]
    assert "secret" not in response.text


def test_remove_settings_deletes_global_key(monkeypatch):
    database = SettingsDatabase({
        "provider": "groq",
        "model": "model",
        "encrypted_api_key": "ciphertext",
    })
    monkeypatch.setattr(main, "get_db", lambda: database)

    async def scenario():
        async with api_client() as client:
            return await client.delete("/settings/ai")

    response = asyncio.run(scenario())
    assert response.status_code == 200
    assert response.json() == {
        "deleted": True,
        "configured": False,
        "has_api_key": False,
    }
    assert database.row is None
