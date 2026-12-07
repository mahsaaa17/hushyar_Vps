import json
import urllib.error
import urllib.parse
import urllib.request


PROVIDERS = {
    "groq": {
        "name": "Groq",
        "endpoint": "https://api.groq.com/openai/v1/chat/completions",
        "format": "openai",
    },
    "openai": {
        "name": "OpenAI",
        "endpoint": "https://api.openai.com/v1/chat/completions",
        "format": "openai",
    },
    "gemini": {
        "name": "Google Gemini",
        "endpoint": "https://generativelanguage.googleapis.com/v1beta/models/",
        "format": "gemini",
    },
}


class ProviderError(RuntimeError):
    def __init__(self, category, status=None):
        super().__init__(category)
        self.category = category
        self.status = status


def _provider_error_category(status, body):
    error_body = body.get("error") if isinstance(body, dict) else {}
    if not isinstance(error_body, dict):
        error_body = {}
    code = str(error_body.get("code", "")).lower()
    message = str(error_body.get("message", "")).lower()
    combined = f"{code} {message}"

    if "insufficient_quota" in combined or "billing" in combined or "quota" in combined:
        return "quota"
    if status in (401, 403):
        return "authentication"
    if status == 404 or "model_not_found" in combined or (
        status == 400 and "model" in combined
    ):
        return "model"
    if status == 429:
        return "rate_limit"
    if status >= 500:
        return "provider_unavailable"
    return "provider_rejected"


def chat(provider, model, api_key, messages, temperature=0.2, return_metadata=False):
    if provider not in PROVIDERS:
        raise ProviderError("unsupported_provider")

    if not api_key:
        raise ProviderError("missing_api_key")

    config = PROVIDERS[provider]

    if config["format"] == "openai":
        url = config["endpoint"]
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }

        if provider == "groq" and model == "openai/gpt-oss-120b":
            payload["max_completion_tokens"] = 4096
            payload["reasoning_effort"] = "low"

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "Hooshyar/1.0",
        }
    else:
        url = (
            config["endpoint"]
            + urllib.parse.quote(model, safe="")
            + ":generateContent?key="
            + urllib.parse.quote(api_key, safe="")
        )
        contents = []
        for message in messages:
            role = "model" if message["role"] == "assistant" else "user"
            contents.append({
                "role": role,
                "parts": [{"text": message["content"]}],
            })
        payload = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": 4096,
                "responseMimeType": "application/json",
            },
        }
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Hooshyar/1.0",
        }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.build_opener(
            urllib.request.ProxyHandler()
        ).open(request, timeout=120) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read().decode("utf-8", errors="replace"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            body = {}
        raise ProviderError(
            _provider_error_category(error.code, body),
            status=error.code,
        ) from None
    except (TimeoutError, urllib.error.URLError, OSError):
        raise ProviderError("network") from None
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        raise ProviderError("invalid_response") from None

    try:
        if config["format"] == "openai":
            choice = result["choices"][0]
            content = choice["message"]["content"]
            metadata = {
                "finish_reason": choice.get("finish_reason"),
                "usage": result.get("usage"),
            }
        else:
            candidate = result["candidates"][0]
            content = candidate["content"]["parts"][0]["text"]
            metadata = {
                "finish_reason": candidate.get("finishReason"),
                "usage": result.get("usageMetadata"),
            }
    except (KeyError, IndexError, TypeError):
        raise ProviderError("invalid_response") from None

    if return_metadata:
        return {"content": content, "metadata": metadata}
    return content
