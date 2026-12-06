import os
import json
import urllib.request
import urllib.error
import urllib.parse


PROVIDERS = {
    "groq": {
        "name": "Groq",
        "endpoint": "https://api.groq.com/openai/v1/chat/completions",
        "format": "openai"
    },
    "openai": {
        "name": "OpenAI",
        "endpoint": "https://api.openai.com/v1/chat/completions",
        "format": "openai"
    },
    "gemini": {
        "name": "Google Gemini",
        "endpoint": "https://generativelanguage.googleapis.com/v1beta/models/",
        "format": "gemini"
    }
}


def chat(provider, model, api_key, messages, temperature=0.2, return_metadata=False):
    if provider not in PROVIDERS:
        raise ValueError("Unsupported AI provider")

    if not api_key:
        raise ValueError("API key is missing")

    config = PROVIDERS[provider]

    if config["format"] == "openai":
        url = config["endpoint"]

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature
        }

        # تنظیمات اختصاصی برای مدل GPT-OSS در Groq
        if provider == "groq" and model == "openai/gpt-oss-120b":
            payload["max_completion_tokens"] = 4096
            payload["reasoning_effort"] = "low"

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "Hooshyar/1.0"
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
                "parts": [{"text": message["content"]}]
            })

        payload = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature
            }
        }

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Hooshyar/1.0"
        }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST"
    )

    try:
        with urllib.request.build_opener(
            urllib.request.ProxyHandler()
        ).open(request, timeout=120) as response:

            result = json.loads(response.read())

    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"AI provider HTTP {error.code}: {detail[:1500]}"
        )

    except Exception as error:
        raise RuntimeError(
            f"AI connection failed: {type(error).__name__}: {error}"
        )

    if config["format"] == "openai":
        choice = result["choices"][0]
        content = choice["message"]["content"]

        metadata = {
            "finish_reason": choice.get("finish_reason"),
            "usage": result.get("usage")
        }

    else:
        candidate = result["candidates"][0]
        content = candidate["content"]["parts"][0]["text"]

        metadata = {
            "finish_reason": candidate.get("finishReason"),
            "usage": result.get("usageMetadata")
        }

    if return_metadata:
        return {
            "content": content,
            "metadata": metadata
        }

    return content
