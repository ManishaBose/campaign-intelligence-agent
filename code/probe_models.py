"""Probe which deployments/api-versions work on the configured OpenAI-compatible gateway.

Usage: python code/probe_models.py [--deployments gpt-4.1 gpt-4o ...] [--versions 2024-10-21 ...]
Reads OPENAI_API_KEY and OPENAI_ENDPOINT from .env (repo root or code/). Never prints the key.
OPENAI_ENDPOINT may be a full chat-completions URL; the base, deployment and api-version are parsed from it.
"""
import argparse
import base64
import io
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from openai import AzureOpenAI

ROOT = Path(__file__).resolve().parent.parent
DEPLOYMENTS = ["gpt-4.1", "gpt-4.1-mini", "gpt-4o", "gpt-4o-mini", "gpt-5", "gpt-5-mini", "o4-mini"]
VERSIONS = ["2024-10-21", "2024-08-01-preview", "2024-12-01-preview", "2025-01-01-preview", "2025-03-01-preview"]
SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "rule",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "min_confirmed_outcomes": {"type": "integer"},
                "uses_reference_extract": {"type": "boolean"},
            },
            "required": ["min_confirmed_outcomes", "uses_reference_extract"],
            "additionalProperties": False,
        },
    },
}
TOOL = {
    "type": "function",
    "function": {
        "name": "get_delivery",
        "description": "Fetch a delivery record.",
        "parameters": {
            "type": "object",
            "properties": {"delivery_id": {"type": "string"}},
            "required": ["delivery_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
}


def parse_endpoint(raw):
    raw = raw.strip().lstrip("=").strip()
    url = urlparse(raw)
    base = f"{url.scheme}://{url.netloc}"
    match = re.match(r"(.*?)/openai/deployments/([^/]+)", url.path)
    prefix = match.group(1) if match else url.path.rstrip("/")
    deployment = match.group(2) if match else None
    version = parse_qs(url.query).get("api-version", [None])[0]
    return base + prefix, deployment, version


def sample_image_b64():
    from PIL import Image

    path = next((ROOT / "dataset" / "media").rglob("*.jpg"))
    img = Image.open(path).convert("RGB")
    img.thumbnail((512, 512))
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return base64.b64encode(buf.getvalue()).decode()


def timed(fn):
    start = time.time()
    try:
        resp = fn()
        usage = getattr(resp, "usage", None)
        tokens = (usage.prompt_tokens, usage.completion_tokens) if usage else None
        return True, round(time.time() - start, 1), tokens, resp
    except Exception as exc:
        return False, round(time.time() - start, 1), None, str(exc)[:160]


def probe(client, model, image_b64):
    def chat(**kw):
        return client.chat.completions.create(model=model, max_completion_tokens=1500, **kw)

    results = {}
    ok, sec, tok, r = timed(lambda: chat(messages=[{"role": "user", "content": "Reply with the single word: ready"}]))
    results["text"] = (ok, sec, tok, None if ok else r)
    if not ok:
        return results
    ok, sec, tok, r = timed(lambda: chat(
        messages=[{"role": "user", "content": "Rule: require at least 15 confirmed outcomes; use only the reference extract."}],
        response_format=SCHEMA))
    valid = False
    if ok:
        try:
            json.loads(r.choices[0].message.content)
            valid = True
        except (ValueError, TypeError):
            pass
    results["structured"] = (ok and valid, sec, tok, None if ok else r)
    ok, sec, tok, r = timed(lambda: chat(
        messages=[{"role": "user", "content": "Look up delivery_04."}], tools=[TOOL], tool_choice="required"))
    results["tool_call"] = (ok and bool(r.choices[0].message.tool_calls), sec, tok, None if ok else r)
    ok, sec, tok, r = timed(lambda: chat(messages=[{"role": "user", "content": [
        {"type": "text", "text": "Describe this ad image in one sentence."},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}}]}]))
    results["vision"] = (ok, sec, tok, None if ok else r)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--deployments", nargs="*")
    parser.add_argument("--versions", nargs="*")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    load_dotenv(ROOT / "code" / ".env")
    base, env_deployment, env_version = parse_endpoint(os.environ["OPENAI_ENDPOINT"])
    key = os.environ["OPENAI_API_KEY"]
    deployments = args.deployments or list(dict.fromkeys([env_deployment, *DEPLOYMENTS]))
    versions = args.versions or list(dict.fromkeys([env_version, *VERSIONS]))
    print(f"base={base}")
    image_b64 = sample_image_b64()
    for model in deployments:
        if not model:
            continue
        for version in versions:
            if not version:
                continue
            client = AzureOpenAI(azure_endpoint=base, api_key=key, api_version=version, max_retries=0, timeout=60)
            results = probe(client, model, image_b64)
            if not results["text"][0]:
                print(f"{model} @ {version}: text FAILED {results['text'][3]}")
                continue
            print(f"\n== {model} @ {version}")
            for name, (ok, sec, tok, err) in results.items():
                print(f"  {name:10} ok={ok} {sec}s tokens(in,out)={tok} {err or ''}")
            break


if __name__ == "__main__":
    main()
