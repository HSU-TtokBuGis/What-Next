"""Small optional OpenAI transport shared by the replaceable adapters."""

import json
import os


def select_provider(requested):
    if requested == "openai" and not os.environ.get("OPENAI_API_KEY", "").strip():
        return "mock", ["OPENAI_API_KEY is missing; falling back to MOCK for all AI stages."]
    return requested, []


def create_client():
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("Install API dependency: python -m pip install -r ai/requirements.txt") from exc
    return OpenAI(timeout=120.0, max_retries=1)


def request_json(client, model, system_prompt, content):
    response = client.chat.completions.create(
        model=model,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content},
        ],
    )
    choice = response.choices[0]
    if choice.finish_reason != "stop" or not choice.message.content:
        raise ValueError("Model response was incomplete or refused; no valid draft available.")
    result = json.loads(choice.message.content)
    if not isinstance(result, dict):
        raise ValueError("Provider must return a JSON object.")
    return result
