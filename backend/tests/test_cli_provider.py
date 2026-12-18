import asyncio
import json
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import httpx
from app.config import Settings, LLMProviderConfig
from app.services import llm_provider as llm

CONTRACT = {
    "type": "object",
    "required": ["ok"],
    "properties": {"ok": {"type": "boolean"}},
}


def cli(program, mode="stdin", **options):
    args = ["-c", program]
    if mode != "stdin":
        args.append("{prompt_file}" if mode == "prompt_file" else "{prompt}")
    return LLMProviderConfig(
        id="runner",
        name="Local CLI",
        provider_type="cli_command",
        executable=sys.executable,
        args=args,
        input_mode=mode,
        **options,
    )


@pytest.mark.asyncio
async def test_prompt_file_unicode_cleanup_and_exec(monkeypatch, tmp_path):
    provider = cli(
        """import json,pathlib,sys,os
path=pathlib.Path(sys.argv[1])
print(json.dumps(dict(ok=True,path=str(path),body=path.read_text(encoding="utf8"),env=os.getenv("STUDIO_TEST"),cwd=os.getcwd())))""",
        "prompt_file",
        working_dir=str(tmp_path),
        env_overrides={"STUDIO_TEST": "test"},
    )
    launch = AsyncMock(wraps=asyncio.create_subprocess_exec)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    prompt = "café 🗺 地図" * 3000
    result = await llm.complete_json(provider, "system", prompt, CONTRACT)
    assert prompt in result["body"] and json.dumps(CONTRACT) in result["body"]
    assert not Path(result["path"]).exists()
    assert result["env"] == "test" and Path(result["cwd"]) == tmp_path
    assert launch.call_args.kwargs["shell"] is False
    assert all(prompt not in a for a in launch.call_args.args)


@pytest.mark.asyncio
async def test_stdin_ansi_fences():
    provider = cli(r"""import sys,json
print("\033[31mStarting\033[0m\n```json\n{}\n```")
print("```json\n"+json.dumps(dict(ok=True,text=sys.stdin.buffer.read().decode("utf8")))+"\n```")""")
    result = await llm.complete_json(provider, "setup", "Été", CONTRACT)
    assert result["ok"] and "Été" in result["text"]


def test_extract_outer_balanced():
    payload = {"nested": {"text": 'brace } with " and { inside'}}
    assert (
        llm.extract_json_payload("status {not json} " + json.dumps(payload) + " done")
        == payload
    )


@pytest.mark.asyncio
async def test_argv_one_argument():
    provider = cli(
        "import sys,json; print(json.dumps(dict(ok=len(sys.argv)==2,prompt=sys.argv[1])))",
        "arg",
    )
    result = await llm.complete_json(
        provider, "setup", 'a "quoted" & | ; title', CONTRACT
    )
    assert result["ok"] and '"quoted" & | ;' in result["prompt"]


@pytest.mark.asyncio
async def test_timeout_kills_and_removes_file(monkeypatch):
    provider = cli("import time; time.sleep(60)", "prompt_file", timeout_sec=0.3)
    processes = []
    launch = asyncio.create_subprocess_exec

    async def record(*args, **kwargs):
        proc = await launch(*args, **kwargs)
        processes.append((proc, Path(args[-1])))
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", record)
    start = time.perf_counter()
    with pytest.raises(llm.ProviderTimeoutError):
        await llm.complete_json(provider, "setup", "text", CONTRACT)
    assert time.perf_counter() - start < 3
    proc, path = processes[0]
    assert proc.returncode is not None and not path.exists()


@pytest.mark.parametrize(
    ("program", "reason"),
    [
        ("import sys; sys.exit(7)", "code 7"),
        ("print('no response')", "JSON"),
        ("print('I cannot comply with this request')", "declined"),
        ("print('{}')", "schema"),
        ("print('')", "Empty"),
        ("import time; time.sleep(5)", "timed out"),
        (
            "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time; time.sleep(5)']); time.sleep(5)",
            "timed out",
        ),
    ],
)
@pytest.mark.asyncio
async def test_cli_fallback(program, reason):
    cfg = Settings()
    cfg.llm_providers.append(cli(program, timeout_sec=0.5))
    attempts = []

    async def execute(provider):
        attempts.append(provider.id)
        if provider.id == "local_gemma4":
            return {"ok": True}
        return await llm.complete_json(provider, "s", "u", CONTRACT)

    data, meta = await llm.routed(cfg, "runner", execute)
    assert meta["latency_ms"] < 3000
    assert attempts == ["runner", "local_gemma4"] and data["ok"]
    assert meta["fallback_from"] == "runner" and meta["provider_used"] == "local_gemma4"
    assert reason in meta["fallback_reason"] and meta["latency_ms"] > 0


@pytest.mark.asyncio
async def test_failure_preview_and_no_recursion():
    cfg = Settings()
    runner = cli('import sys; print("bad model",file=sys.stderr);sys.exit(2)')
    cfg.llm_providers.append(runner)
    result = await llm.smoke_test(runner)
    assert not result["ok"] and result["raw_preview"] == "bad model"
    execute = AsyncMock(side_effect=llm.ProviderError("Error"))
    for enabled, fallback in [(False, "local_gemma4"), (True, "runner")]:
        cfg.routing.auto_fallback_on_error = enabled
        cfg.routing.fallback_provider_id = fallback
        with pytest.raises(llm.ProviderError):
            await llm.routed(cfg, "runner", execute)
    assert execute.await_count == 2


@pytest.mark.asyncio
async def test_dialogue_is_not_a_provider_decline():
    contract = {"type": "object", "required": ["text"]}
    line = "I can't open that door."
    dialogue = cli(f"print({json.dumps({'text': line})!r})")
    assert await llm.complete_json(dialogue, "play", "test", contract) == {"text": line}
    refusal = cli('print(\'{"text":"I cannot comply with your request"}\')')
    with pytest.raises(llm.ProviderError, match="declined"):
        await llm.complete_json(refusal, "play", "test", contract)


@pytest.mark.asyncio
async def test_subprocess_to_http_fallback(monkeypatch):
    cfg = Settings()
    cfg.llm_providers.append(cli("print('invalid')"))
    cfg.provider("local_gemma4").base_url = "http://testserver/v1"

    async def respond(client, request, **kwargs):
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        assert body["response_format"]["json_schema"]["schema"] == CONTRACT
        assert body["messages"] == [
            {"role": "system", "content": "task"},
            {"role": "user", "content": "input"},
        ]
        return httpx.Response(
            200,
            request=request,
            json={"choices": [{"message": {"content": '{"ok":true}'}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", respond)
    result, meta = await llm.routed(
        cfg, "runner", lambda p: llm.complete_json(p, "task", "input", CONTRACT)
    )
    assert result == {"ok": True} and meta["provider_used"] == "local_gemma4"
    assert meta["fallback_from"] == "runner"
