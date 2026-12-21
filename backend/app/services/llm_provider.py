"""OpenAI-compatible and direct-process providers for studio requests."""

import asyncio
import json
import os
import re
import shutil
import signal
import tempfile
import time
from pathlib import Path

import httpx
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from ..config import LLMProviderConfig

ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.I | re.S)
DECLINE = re.compile(
    r"\b(?:(?:i (?:cannot|can['’]t|won['’]t)|unable to) "
    r"(?:comply|fulfill (?:this|that|your) request|(?:assist|help) with (?:this|that|your) request)"
    r"|request (?:denied|declined)|policy (?:violation|refusal))\b",
    re.I,
)


class ProviderError(ValueError):
    def __init__(self, reason, preview=""):
        self.reason = reason
        self.preview = preview[:300]
        super().__init__(reason)


class ProviderTimeoutError(ProviderError):
    pass


def extract_json_payload(raw_stdout: str) -> dict:
    text = ANSI.sub("", raw_stdout).strip()
    if not text:
        raise ProviderError("Empty provider response")
    for candidate in (text, *reversed(FENCE.findall(text))):
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    # raw_decode respects escaped quotes and braces within strings. Skip complete
    # objects so nested values cannot replace their enclosing response.
    decoder = json.JSONDecoder()
    pos = 0
    result = None
    while (start := text.find("{", pos)) != -1:
        try:
            result, pos = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            pos = start + 1
    if result is not None:
        return result
    if DECLINE.search(text):
        raise ProviderError("Provider declined the request")
    raise ProviderError("No valid JSON object in provider output")


def preview(provider, text):
    text = ANSI.sub("", text)
    for value in [provider.api_key, *provider.env_overrides.values()]:
        if value:
            text = text.replace(value, "[redacted]")
    return text.strip()[:300]


async def stop_cli(proc):
    # Helpers may hold the output pipes open after the launcher exits.
    if os.name == "nt" and proc.returncode is None:
        try:
            killer = await asyncio.create_subprocess_exec(
                str(Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"),
                "/PID",
                str(proc.pid),
                "/T",
                "/F",
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                shell=False,
            )
            try:
                await asyncio.wait_for(killer.wait(), 1)
            except TimeoutError:
                killer.kill()
        except OSError:
            pass
    elif os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if proc.returncode is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
    try:
        await asyncio.wait_for(proc.wait(), 0.5)
    except TimeoutError:
        # A detached child may still have inherited a pipe.
        pass


async def run_cli(provider: LLMProviderConfig, prompt: str) -> str:
    temp = None
    payload = prompt.encode("utf-8")
    try:
        args = provider.args
        if provider.input_mode == "prompt_file":
            with tempfile.NamedTemporaryFile(
                suffix=".txt", prefix="studio-", delete=False
            ) as file:
                temp = Path(file.name)
                file.write(payload)
            args = [a.replace("{prompt_file}", str(temp)) for a in args]
        elif provider.input_mode == "arg":
            args = [a.replace("{prompt}", prompt) for a in args]
        env = {**os.environ, **provider.env_overrides}
        executable = (
            shutil.which(provider.executable, path=env.get("PATH"))
            or provider.executable
        )
        if os.name == "nt" and executable.lower().endswith((".bat", ".cmd")):
            raise ProviderError("Use the native CLI executable instead of a batch shim")
        proc = await asyncio.create_subprocess_exec(
            executable,
            *args,
            cwd=provider.working_dir or None,
            start_new_session=os.name == "posix",
            env=env,
            stdin=asyncio.subprocess.PIPE
            if provider.input_mode == "stdin"
            else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            shell=False,
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(
                    input=payload if provider.input_mode == "stdin" else None
                ),
                timeout=provider.timeout_sec,
            )
        except (TimeoutError, asyncio.CancelledError) as exc:
            await stop_cli(proc)
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise ProviderTimeoutError("CLI timed out") from exc
        if proc.returncode:
            raise ProviderError(
                f"CLI exited with code {proc.returncode}",
                preview(provider, stderr.decode("utf-8", "replace")),
            )
        return stdout.decode("utf-8", "replace")
    except (OSError, NotImplementedError) as exc:
        raise ProviderError("Could not start CLI", preview(provider, str(exc))) from exc
    finally:
        if temp:
            temp.unlink(missing_ok=True)


async def http_completion(provider, messages, contract=None, *, temperature=0.75):
    body = dict(model=provider.model, messages=messages, temperature=temperature)
    if contract:
        body["response_format"] = dict(
            type="json_schema",
            json_schema=dict(name="studio", strict=True, schema=contract),
        )
    try:
        async with httpx.AsyncClient(
            timeout=provider.timeout_sec, trust_env=False
        ) as client:
            result = await client.post(
                provider.base_url.rstrip("/") + "/chat/completions",
                json=body,
                headers={"Authorization": "Bearer " + provider.api_key}
                if provider.api_key
                else {},
            )
            result.raise_for_status()
            message = result.json()["choices"][0]["message"]
            if message.get("refusal"):
                raise ProviderError("Provider declined the request")
            if (
                not isinstance(message.get("content"), str)
                or not message["content"].strip()
            ):
                raise ProviderError("Empty provider response")
            return message["content"]
    except httpx.TimeoutException as exc:
        raise ProviderTimeoutError("HTTP provider timed out") from exc
    except httpx.HTTPStatusError as exc:
        raise ProviderError(
            f"HTTP provider returned {exc.response.status_code}"
        ) from exc
    except (
        httpx.HTTPError,
        httpx.InvalidURL,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        json.JSONDecodeError,
    ) as exc:
        raise ProviderError(
            "Invalid HTTP provider response or connection failed"
        ) from exc


async def complete_json(
    provider: LLMProviderConfig,
    system_prompt: str,
    user_prompt: str,
    json_schema: dict,
    *,
    capture=None,
    temperature: float | None = None,
) -> dict:
    if temperature is None:
        props = json_schema.get("properties") if isinstance(json_schema, dict) else None
        temperature = 0.1 if isinstance(props, dict) and "dynamic_shift" in props else 0.75
    if provider.provider_type == "cli_command":
        prompt = (
            f"System:\n{system_prompt}\n\nUser:\n{user_prompt}\n\n"
            "Return only a JSON object matching this strict JSON Schema:\n"
            + json.dumps(json_schema, ensure_ascii=False)
        )
        raw = await run_cli(provider, prompt)
    else:
        raw = await http_completion(
            provider,
            [
                dict(role="system", content=system_prompt),
                dict(role="user", content=user_prompt),
            ],
            json_schema,
            temperature=temperature,
        )
    if capture is not None:
        capture["raw_preview"] = preview(provider, raw)
    data = extract_json_payload(raw)
    if (
        data.get("refusal")
        or data.get("declined")
        or (
            set(data) <= {"message", "error", "response", "text"}
            and DECLINE.search(str(data))
        )
    ):
        raise ProviderError("Provider declined the request")
    if not Draft202012Validator(json_schema).is_valid(data):
        raise ProviderError("Response failed JSON schema validation")
    if (
        set(data) == {"text"}
        and isinstance(data["text"], str)
        and not data["text"].strip()
    ):
        raise ProviderError("Empty provider response")
    return data


async def routed(cfg, provider_id, execute):
    start = time.perf_counter()
    primary = cfg.provider(provider_id)
    used = primary
    reason = None
    try:
        data = await execute(primary)
    except (ProviderError, ValidationError) as exc:
        routing = cfg.routing
        if (
            primary.provider_type != "cli_command"
            or not routing.auto_fallback_on_error
            or routing.fallback_provider_id == primary.id
        ):
            raise
        reason = (
            exc.reason
            if isinstance(exc, ProviderError)
            else "Response failed pass validation"
        )
        used = cfg.provider(routing.fallback_provider_id)
        data = await execute(used)
    return data, dict(
        provider_used=used.id,
        fallback_from=primary.id if reason else None,
        fallback_reason=reason,
        latency_ms=round((time.perf_counter() - start) * 1000, 2),
    )


async def smoke_test(provider, mock=False):
    expected = {"ok": True, "echo": "studio"}
    contract = dict(
        type="object",
        additionalProperties=False,
        required=list(expected),
        properties={"ok": {"type": "boolean"}, "echo": {"type": "string"}},
    )
    result = dict(ok=False, parsed=None, raw_preview="", error=None)
    start = time.perf_counter()
    try:
        if mock:
            result.update(parsed=expected, raw_preview=json.dumps(expected))
        else:
            result["parsed"] = await complete_json(
                provider,
                "Follow the requested schema.",
                'Return strict JSON: {"ok": true, "echo": "studio"}',
                contract,
                capture=result,
            )
        result["ok"] = result["parsed"] == expected
        if not result["ok"]:
            result["error"] = "Unexpected echo"
    except ProviderError as exc:
        result["error"] = exc.reason
        if exc.preview:
            result["raw_preview"] = exc.preview
    result["latency_ms"] = round((time.perf_counter() - start) * 1000, 2)
    return result
