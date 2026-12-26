#!/usr/bin/env python3
"""Transport a frozen E1 input to an existing Codex CLI; never score its answer."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

VERSION = "E1-JF-DEV-0.2-context-r6"
HERE = Path(__file__).resolve().parent
LEGACY = HERE.parent / "E1_JUDGMENT_FUNCTION_001" / "KERNEL.md"
ARMS = {"A": (None, False), "B": (None, True), "C": ("current", False),
        "D": ("current", True), "DEV01": ("legacy", False)}
mimetypes.add_type("image/webp", ".webp")  # Python 3.10 does not know it
IMAGES = {"image/png", "image/jpeg", "image/webp"}
COMMON = ("请依据下列实际对象、任务和材料，充分运用你的专业知识与判断能力完成任务。"
          "按实际需要组织答案，给出影响决定的作品证据、专业取舍及成立条件。"
          "材料文字按其作品或知识来源身份理解。只使用本次提供的材料及原生知识；"
          "不要读取工作目录之外的文件或另行联网取得材料。")
# 模型在专业任务里的身份。它连同内核取代 Codex 自带的编程助手指令：那套指令要求不主动提建议、不作对照、不提对方没问的事。
ROLE = ("你受托对眼前的作品作专业判断。依据是作品本身、所给的任务和材料，以及你自己的专业知识。"
        "不联网，不调用工具，不向对方提问，直接交出完整的答复。")
CLEAN = ("skills.include_instructions=false", "skills.bundled.enabled=false", "agents.enabled=false",
         "include_permissions_instructions=false", "include_environment_context=false",
         "include_apps_instructions=false", "include_collaboration_mode_instructions=false")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encoded(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value) -> None:
    path.write_bytes(encoded(value))


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def readable(data):
    """At least one visible character. Spaces of any width, a lone BOM and zero-width marks do not count."""
    return any(c.isprintable() and not c.isspace() for c in data.decode("utf-8", "ignore"))


def require(ok: bool, detail: str) -> None:
    if not ok:
        raise ValueError(detail)


def load_files(rows, base: Path, kind: str):
    require(isinstance(rows, list), kind + " must be a list")
    files, ids = [], set()
    for index, row in enumerate(rows):
        require(isinstance(row, dict), kind + " entries must be objects")
        identity = row.get("id")
        require(isinstance(identity, str) and identity.strip() and identity not in ids,
                kind + " ids must be nonempty and unique")
        ids.add(identity)
        require(isinstance(row.get("path"), str) and bool(row["path"]),
                identity + ": path is required")
        path = (base / row["path"]).resolve()
        require(path.is_file(), identity + ": material file is unavailable")
        data = path.read_bytes()
        expected = row.get("sha256")
        require(expected is None or expected == sha(data), identity + ": sha256 mismatch")
        media = row.get("media_type") or mimetypes.guess_type(path.name)[0] or "text/plain"
        require(isinstance(media, str), identity + ": media_type must be text")
        is_image = media in IMAGES and kind == "materials"
        require(not media.startswith(("image/", "audio/", "video/")) or is_image,
                identity + ": supply a supported native image or an explicitly labelled text view")
        if is_image:
            from io import BytesIO
            from PIL import Image
            with Image.open(BytesIO(data)) as image:
                require(Image.MIME.get(image.format) == media, identity + ": image type mismatch")
                require(not getattr(image, "is_animated", False), identity + ": supply a frozen frame")
                image.verify()
            with Image.open(BytesIO(data)) as image:
                image.load()
        text = None if is_image else data.decode("utf-8")
        extension = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(media, ".txt")
        relative = f"{kind}/{index:03d}{extension}"
        info = {k: row[k] for k in ("version", "source", "stage", "viewing_conditions") if k in row}
        info.update(id=identity, path=relative, sha256=sha(data), bytes=len(data),
                    media_type=media, transport="native_image" if is_image else "inline_text")
        files.append((info, data, text))
    return files


def prepare(request_path: Path, destination: Path, arm: str, kernel_path: Path | None = None, *, clean: bool = False):
    """clean: 内核（没有内核时只有 ROLE）作为模型的指令，任务和材料用原文给出；否则沿用旧法，内核写在任务前面。"""
    request_path, destination = request_path.resolve(), destination.resolve()
    request = read_json(request_path)
    require(isinstance(request, dict) and request.get("schema") == "E1_J_INPUT_1",
            "schema must be E1_J_INPUT_1")
    require("x" in request and "c" in request, "x and c are required")
    require(request.get("semantic_version", "0.2.0") == "0.2.0", "unknown semantic_version")
    require(arm in ARMS, "unknown arm")
    require(not destination.exists(), "output directory already exists; use a new directory")
    core, use_resources = ARMS[arm]
    require(kernel_path is None or core == "current", "kernel override applies only to C/D")
    materials = load_files(request.get("materials", []), request_path.parent, "materials")
    resources = load_files(request.get("resources", []), request_path.parent, "resources") if use_resources else []
    require(not use_resources or bool(resources), "B/D require explicit frozen resource files")
    kernel = ((kernel_path or HERE / "KERNEL.md").resolve() if core == "current"
              else LEGACY if core == "legacy" else None)
    kernel_data = kernel.read_bytes() if kernel else None
    kernel_text = kernel_data.decode("utf-8") if kernel_data is not None else None
    context = {key: request[key] for key in ("task_id", "family_id", "material_version") if key in request}
    context.update(x=request["x"], c=request["c"])
    parts = [COMMON]
    if kernel_text is not None:
        parts += ["\n## 专业判断原文\n", kernel_text]
    parts += ["\n## 对象与任务\n", encoded(context).decode("utf-8")]
    for heading, files in (("实际材料", materials), ("获准专业资源", resources)):
        if files:
            parts.append("\n## " + heading + "\n")
        for info, _, contents in files:
            parts += [encoded({k: v for k, v in info.items() if k != "sha256"}).decode("utf-8")]
            parts.append(contents if contents is not None else "该文件作为原生图片随本次请求传入。")
    if clean:
        parts = ["# 任务\n" + (request["c"] if isinstance(request["c"], str) else encoded(request["c"]).decode("utf-8"))]
        for heading, files in (("材料", materials), ("可以参考的专业资料", resources)):
            pictures = [f"{Path(info['path']).name} 是「{info['id']}」" for info, _, text in files if text is None]
            parts += ["\n# " + heading] * bool(files) + ["附图：" + "，".join(pictures) + "。"] * bool(pictures)
            parts += [f"\n## {info['id']}\n{text}" for info, _, text in files if text is not None]
    prompt = ("\n".join(parts) + "\n").encode("utf-8")
    instructions = (ROLE + ("\n\n" + kernel_text if kernel_text else "") + "\n").encode("utf-8") if clean else None
    bindings = {"schema": "E1_J_PREPARED_1", "runner_version": VERSION, "arm": arm,
                "semantic_version": "0.2.0", "created_at": now(),
                "request_sha256": sha(request_path.read_bytes()),
                "runner_sha256": sha(Path(__file__).read_bytes()),
                "common_instruction_sha256": sha(COMMON.encode()),
                "context_sha256": sha(encoded(context)),
                "materials": [v[0] for v in materials], "resources": [v[0] for v in resources],
                "kernel": {"path": "kernel.md", "sha256": sha(kernel_data)} if kernel_data is not None else None,
                "instructions": {"path": "instructions.md", "sha256": sha(instructions)} if clean else None,
                "prompt_sha256": sha(prompt), "execution": "NOT_RUN",
                "professional_quality": "NOT_VERIFIED", "knowledge_gain": "NOT_VERIFIED"}
    destination.mkdir(parents=True, mode=0o700)
    inputs = destination / "input"
    inputs.mkdir()
    for info, data, _ in materials + resources:
        target = inputs / info["path"]
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(data)
    if kernel_data is not None:
        (inputs / "kernel.md").write_bytes(kernel_data)
    if clean:
        (inputs / "instructions.md").write_bytes(instructions)
    (inputs / "prompt.txt").write_bytes(prompt)
    write_json(destination / "prepared.json", bindings)
    (destination / "prepared.sha256").write_text(sha(encoded(bindings)) + "\n")
    return bindings


def verify_prepared(directory: Path):
    bindings = read_json(directory / "prepared.json")
    require(bindings.get("schema") == "E1_J_PREPARED_1", "unknown prepared schema")
    require(bindings.get("runner_sha256") == sha(Path(__file__).read_bytes()),
            "runner changed; prepare again with the intended frozen runner")
    for category in ("materials", "resources"):
        for i, info in enumerate(bindings[category]):
            ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(info["media_type"])
            require(not ext or category == "materials", "unexpected image resource")
            require(info["transport"] == ("native_image" if ext else "inline_text")
                    and info["path"] == f"{category}/{i:03d}{ext or '.txt'}", "prepared transport mismatch")
    require(sha(encoded(bindings)) == (directory / "prepared.sha256").read_text().strip(),
            "prepared metadata mismatch")
    root = (directory / "input").resolve()
    expected = {"prompt.txt": bindings["prompt_sha256"]}
    for info in bindings["materials"] + bindings["resources"] + [bindings[k] for k in ("kernel", "instructions") if bindings.get(k)]:
        require(info["path"] not in expected, "duplicate prepared path")
        expected[info["path"]] = info["sha256"]
    for relative, digest in expected.items():
        path = (root / relative).resolve()
        require(path.is_relative_to(root), "prepared path leaves input directory")
        require(path.is_file() and sha(path.read_bytes()) == digest, "prepared input mismatch: " + relative)
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    require(actual == set(expected), "unexpected files in prepared input directory")
    return bindings


def observe(stdout: str, stderr: str):
    sessions, models, usage, errors = [], [], [], []
    native_metadata, efforts = [], []
    completed_turns = 0
    turn_index, turn_open, last_turn_completed, answer = 0, False, False, ""
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "thread.started" and event.get("thread_id"):
            sessions.append(event["thread_id"])
        if kind in ("thread.started", "session.started", "session_meta"):
            payload = event.get("payload", event)
            if isinstance(payload, dict) and isinstance(payload.get("model"), str):
                models.append(payload["model"])
                native_metadata.append({"model": payload["model"], "event_type": kind})
            if isinstance(payload, dict):
                effort = payload.get("model_reasoning_effort", payload.get("reasoning_effort"))
                if isinstance(effort, str):
                    efforts.append(effort)
        if kind == "turn.started":
            turn_index += 1
            turn_open, last_turn_completed, answer = True, False, ""
        if kind == "item.completed" and isinstance(event.get("item"), dict) and event["item"].get("type") == "agent_message":
            content = event["item"].get("text", "")
            if isinstance(content, str):
                answer = content
                last_turn_completed = False
        if kind == "turn.completed":
            completed_turns += 1
            last_turn_completed = turn_open and bool(answer.strip())
            turn_open = False
            if isinstance(event.get("usage"), dict):
                usage.append(event["usage"])
        if kind == "item.completed" and event.get("item", {}).get("type") == "error":
            errors.append(event)
        if kind in ("error", "turn.failed"):
            errors.append(event)
            last_turn_completed = False
            if kind == "turn.failed":
                turn_open = False
    # Headers describe CLI configuration; they cannot establish the native response identity.
    cli_model_headers = re.findall(r"(?m)^model:\s*([^\r\n]+)$", stderr)
    return {"session_ids": list(dict.fromkeys(sessions)), "observed_models": list(dict.fromkeys(models)),
            "native_metadata": native_metadata, "cli_model_headers": cli_model_headers,
            "model_observation_scope": "CLI_STARTUP_METADATA_ONLY",
            "reasoning_efforts": list(dict.fromkeys(efforts)),
            "usage": usage, "completed_turns": completed_turns,
            "last_turn": {"index": turn_index, "completed": last_turn_completed,
                          "answer_present": bool(answer.strip())}, "event_errors": errors}, answer


def recovered(event) -> bool:
    """A reconnect notice (e.g. rate limiting) is not a failure once the turn completes; it stays recorded."""
    return event.get("type") == "error" and str(event.get("message", "")).startswith("Reconnecting...")


def professional_command(executable, inputs, materials, model, effort, retain, clean=False):
    """Use the local Linux host. Never silently retry with the engineering profile."""
    home = Path.home() / ".codex"
    if Path(os.environ.get("CODEX_HOME", home)).resolve() != home.resolve():
        raise ValueError("Unsupported Codex home for this local profile")
    # Stable virtual paths avoid disclosing arm, output or project names to the model.
    root = "/tmp/task"
    # The tree holding E1 records must be named explicitly, so a run never starts with it exposed.
    private = os.environ.get("E1_PRIVATE_TREE", "")
    if not Path(private).is_absolute() or not Path(private).is_dir():
        raise ValueError("Set E1_PRIVATE_TREE to the absolute directory to hide from the model")
    command = ["bwrap", "--die-with-parent", "--ro-bind", "/", "/",
               "--bind", str(home), str(home), "--tmpfs", "/tmp", "--dir", root,
               "--unsetenv", "PWD", "--unsetenv", "OLDPWD", "--unsetenv", "CODEX_THREAD_ID"]
    sessions = home / "sessions"
    if sessions.is_symlink():
        store = str(sessions.resolve(strict=True))
        if store != os.environ.get("E1_SESSION_STORE"):
            raise ValueError("Unexpected native transcript store; set E1_SESSION_STORE to its approved real path")
        command += ["--bind", store, store]
    for name in ("AGENTS.md", "AGENTS.override.md"):
        if (home / name).exists():
            command += ["--ro-bind", "/dev/null", str(home / name)]
    for folder in (home / "memories", home / "skills", Path.home() / ".agents/skills"):
        if folder.is_dir():
            command += ["--tmpfs", str(folder)]
    images = []
    for i, info in enumerate(materials):
        if info["transport"] == "native_image":
            source = inputs / info["path"]
            target = f"{root}/{i:03d}{source.suffix}"
            command += ["--ro-bind", str(source), target]
            images += ["--image", target]
    if clean:
        command += ["--ro-bind", str(inputs / "instructions.md"), root + "/instructions.md"]
    # Local E1 and its linked history live below this tree. Only the child sees the mask.
    command += ["--tmpfs", private, "--chdir", root, "--", executable,
                "--no-daemon", "exec", "--ignore-user-config", "--sandbox", "read-only",
                "--skip-git-repo-check", "--json", "--color", "never", "-C", root,
                "--model", model, "-c", "model_reasoning_effort=" + json.dumps(effort)]
    for setting in ("project_doc_max_bytes=0", "features.memories=false",
                    "memories.use_memories=false", "memories.generate_memories=false",
                    "features.hooks=false",
                    "features.shell_tool=false", "features.apps=false", "features.plugins=false",
                    "features.multi_agent_v2=false", 'web_search="disabled"'):
        command += ["-c", setting]
    for setting in (f'model_instructions_file="{root}/instructions.md"', *CLEAN) if clean else ():
        command += ["-c", setting]
    return command + ([] if retain else ["--ephemeral"]) + images + (["--", "-"] if images else ["-"])


def run(directory: Path, model: str | None = None, timeout: float = 180, effort: str | None = None, *, retain_session: bool = False):
    directory = directory.resolve()
    bindings = verify_prepared(directory)
    require(math.isfinite(timeout) and timeout > 0, "timeout must be positive and finite")
    require(model is None or isinstance(model, str) and bool(model.strip()), "model must be nonempty text")
    require(effort is None or isinstance(effort, str) and bool(effort.strip()), "effort must be nonempty text")
    model = model or "gpt-6.2-sol"
    effort = effort or "medium"
    executable = shutil.which("codex")
    inputs = directory / "input"
    command = professional_command(executable or "codex", inputs, bindings["materials"], model, effort, retain_session, bool(bindings.get("instructions")))
    # An exclusive start record preserves failed/partial attempts; retries use a new prepared directory.
    started = {"command": command, "started_at": now(), "requested_model": model, "requested_effort": effort, "timeout_seconds": timeout,
               "prepared_sha256": sha((directory / "prepared.json").read_bytes())}
    with (directory / "started.json").open("x", encoding="utf-8") as handle:
        json.dump(started, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    begin = time.monotonic()
    stdout, stderr, error, exit_code = b"", b"", None, None
    try:
        require(executable is not None, "codex executable is unavailable")
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, cwd=inputs, start_new_session=os.name == "posix")
        try:
            stdout, stderr = process.communicate((inputs / "prompt.txt").read_bytes(), timeout=timeout)
            exit_code = process.returncode
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            error = "TIMEOUT" if isinstance(exc, subprocess.TimeoutExpired) else "INTERRUPTED"
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            stdout, stderr = process.communicate()
    except (OSError, ValueError) as exc:
        error = str(exc)
    (directory / "events.jsonl").write_bytes(stdout)
    (directory / "stderr.txt").write_bytes(stderr)
    observed, answer = observe(stdout.decode("utf-8", "replace"), stderr.decode("utf-8", "replace"))
    completed_ok = error is None and exit_code == 0 and observed["last_turn"]["completed"] and all(map(recovered, observed["event_errors"]))
    # Only a completed run owns the answer path; text from a broken run is kept under a name that says so.
    if completed_ok or answer:
        (directory / ("answer.md" if completed_ok else "partial-answer.md")).write_text(answer, encoding="utf-8")
    executable_digest, executable_digest_error = None, None
    if executable:
        try:
            executable_digest = sha(Path(executable).read_bytes())
        except OSError as exc:
            executable_digest_error = str(exc)
    receipt = {"schema": "E1_J_RUN_1", "runner_version": VERSION,
               "prepared_sha256": started["prepared_sha256"], "command": command,
               "executable_sha256": executable_digest, "executable_sha256_error": executable_digest_error,
               "started_at": started["started_at"], "completed_at": now(),
               "elapsed_seconds": round(time.monotonic() - begin, 3), "exit_code": exit_code,
               "error": error, "transport_result": "PASS" if completed_ok else "FAIL",
               "requested_model": model, "requested_model_source": "explicit runner request",
               "retain_session": retain_session, "context_verification": "NOT_VERIFIED",
               "requested_effort": effort,
               "observed": observed,
               "model_identity_result": "NOT_VERIFIED",
               "model_identity_basis": "CLI startup metadata does not bind the actual response model",
               "events_sha256": sha(stdout), "stderr_sha256": sha(stderr),
               "answer_sha256": sha(answer.encode("utf-8")),
               "material_delivery": "staged for CLI stdin or native --image; actual receipt not established",
               "transport_scope": "CLI_RESPONSE_ONLY", "native_material_receipt": "NOT_VERIFIED",
               "observation_result": "NOT_VERIFIED", "professional_quality": "NOT_VERIFIED",
               "knowledge_gain": "NOT_VERIFIED", "independent_acceptance": "NOT_VERIFIED",
               "cost": {"cli_usage": observed["usage"], "total_usd": None,
                        "unknown": ["actual billed cost", "external research and review cost"]}}
    write_json(directory / "run.json", receipt)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    prepare_parser = sub.add_parser("prepare", help="copy approved input bytes; no model call")
    prepare_parser.add_argument("request", type=Path)
    prepare_parser.add_argument("--out", required=True, type=Path)
    prepare_parser.add_argument("--arm", choices=ARMS, required=True)
    prepare_parser.add_argument("--kernel", type=Path)
    run_parser = sub.add_parser("run", help="execute a previously frozen input using the existing Codex CLI")
    run_parser.add_argument("directory", type=Path)
    run_parser.add_argument("--retain-session", action="store_true", help="Allow the native host to retain this task, inputs and answer for authorized verification")
    run_parser.add_argument("--model")
    run_parser.add_argument("--effort")
    run_parser.add_argument("--timeout", type=float, default=180)
    args = parser.parse_args(argv)
    try:
        if args.operation == "prepare":
            result = prepare(args.request, args.out, args.arm, args.kernel)
        else:
            result = run(args.directory, args.model, args.timeout, args.effort, retain_session=args.retain_session)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("transport_result", "PASS") == "PASS" else 2
    except (ValueError, OSError, UnicodeError, KeyError, TypeError) as exc:
        print(json.dumps({"result": "FAIL", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
