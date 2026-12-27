#!/usr/bin/env python3
"""E1 professional judgment function  J(x,c) = M(x,c | K,R).

prepare / run   one frozen condition: A native, B fixed R, C K, D K + fixed R, DEV01 history
e1              the complete function: K, then its own decision whether, what and how to consume KE

The runner transports inputs, calls the approved KE interface and keeps the evidence. It never scores.
"""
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
import zipfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "E1-JF-004-r2"
HERE = Path(__file__).resolve().parent
FACTS = (("stage", "阶段"), ("viewing_conditions", "观看条件"), ("version", "版本"), ("source", "来源"))
LEGACY = HERE.parent / "E1_JUDGMENT_FUNCTION_001" / "KERNEL.md"
ARMS = {"A": (None, False), "B": (None, True), "C": ("current", False),
        "D": ("current", True), "DEV01": ("legacy", False)}
mimetypes.add_type("image/webp", ".webp")  # Python 3.10 does not know it
IMAGES = {"image/png", "image/jpeg", "image/webp"}
# 各条件共用的身份说明，取代 Codex 自带的编程助手指令；有内核时内核接在它后面。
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


def plain(value) -> str:
    return value if isinstance(value, str) else encoded(value).decode("utf-8").strip()


def load(request_path: Path, arm: str, kernel_path: Path | None = None) -> dict:
    """Read the request, works, resources and kernel once; every later step uses these bytes."""
    request_path = Path(request_path).resolve()
    request_data = request_path.read_bytes()
    request = json.loads(request_data.decode("utf-8"))
    require(isinstance(request, dict) and request.get("schema") == "E1_J_INPUT_1",
            "schema must be E1_J_INPUT_1")
    require("x" in request and "c" in request, "x and c are required")
    require(request.get("semantic_version", "0.2.0") == "0.2.0", "unknown semantic_version")
    require(arm in ARMS, "unknown arm")
    core, use_resources = ARMS[arm]
    require(kernel_path is None or core == "current", "kernel override applies only to C/D")
    materials = load_files(request.get("materials", []), request_path.parent, "materials")
    resources = load_files(request.get("resources", []), request_path.parent, "resources") if use_resources else []
    require(not use_resources or bool(resources), "B/D require explicit frozen resource files")
    kernel = ((kernel_path or HERE / "KERNEL.md").resolve() if core == "current"
              else LEGACY if core == "legacy" else None)
    return {"request": request, "request_sha256": sha(request_data), "arm": arm, "materials": materials,
            "resources": resources, "kernel_data": kernel.read_bytes() if kernel else None,
            "runner_sha256": sha(Path(__file__).read_bytes())}


def prepare(request_path: Path, destination: Path, arm: str, kernel_path: Path | None = None):
    return stage(load(request_path, arm, kernel_path), destination)


def stage(loaded: dict, destination: Path, *, extra=(), ask: str = ""):
    """The kernel is the model's instructions; task, works and resources are the prompt.
    extra and ask are used only by the e1 steps and are bound through the prompt digest."""
    destination = Path(destination).resolve()
    require(not destination.exists(), "output directory already exists; use a new directory")
    request, arm, kernel_data = loaded["request"], loaded["arm"], loaded["kernel_data"]
    materials, resources = loaded["materials"], loaded["resources"]
    context = {key: request[key] for key in ("task_id", "family_id", "material_version") if key in request}
    context.update(x=request["x"], c=request["c"])
    parts = ["# 任务\n" + plain(request["c"]), "\n# 判断对象\n" + plain(request["x"])]
    for heading, files in (("材料", materials), ("可以参考的专业资料", resources)):
        parts += ["\n# " + heading] * bool(files)
        for info, _, text in files:
            facts = "；".join(f"{label}：{plain(info[key])}" for key, label in FACTS if key in info)
            name = f"「{info['id']}」" + (f"（{facts}）" if facts else "")
            parts.append(f"附图 {Path(info['path']).name} 是{name}" if text is None else f"\n## {name}\n{text}")
    parts += [f"\n# {title}\n{text}" for title, text in extra] + [f"\n# 这一步要做的\n{ask}"] * bool(ask)
    prompt = ("\n".join(parts) + "\n").encode("utf-8")
    instructions = (ROLE + ("\n\n" + kernel_data.decode("utf-8") if kernel_data else "") + "\n").encode("utf-8")
    bindings = {"schema": "E1_J_PREPARED_1", "runner_version": VERSION, "arm": arm,
                "semantic_version": "0.2.0", "created_at": now(),
                "request_sha256": loaded["request_sha256"], "runner_sha256": loaded["runner_sha256"],
                "role_sha256": sha(ROLE.encode()), "context_sha256": sha(encoded(context)),
                "materials": [v[0] for v in materials], "resources": [v[0] for v in resources],
                "kernel": {"path": "kernel.md", "sha256": sha(kernel_data)} if kernel_data is not None else None,
                "instructions": {"path": "instructions.md", "sha256": sha(instructions)},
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
    for info in bindings["materials"] + bindings["resources"] + [bindings[k] for k in ("kernel", "instructions") if bindings[k]]:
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


def professional_command(executable, inputs, materials, model, effort, retain):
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
    for setting in (f'model_instructions_file="{root}/instructions.md"', *CLEAN):
        command += ["-c", setting]
    return command + ([] if retain else ["--ephemeral"]) + images + (["--", "-"] if images else ["-"])


def run(directory: Path, model: str | None = None, timeout: float = 900, effort: str | None = None, *, retain_session: bool = False):
    directory = directory.resolve()
    bindings = verify_prepared(directory)
    require(math.isfinite(timeout) and timeout > 0, "timeout must be positive and finite")
    require(model is None or isinstance(model, str) and bool(model.strip()), "model must be nonempty text")
    require(effort is None or isinstance(effort, str) and bool(effort.strip()), "effort must be nonempty text")
    model = model or "gpt-6.2-sol"
    effort = effort or "high"
    executable = shutil.which("codex")
    inputs = directory / "input"
    command = professional_command(executable or "codex", inputs, bindings["materials"], model, effort, retain_session)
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


KE_SOURCE = "ce0b05d689737a28a0a0f1fc5cc3a70a4e59da346dcd5e2668a41150478ff839"
KE_ROLES = "8fa75b4cd877e91b71bc521b156718ce7326502e2a9287c6def54cb3b61ede31"
KE_REVIEWED = "49fbbedc2acfbdba3ce871ed7179403c9249a12ddb2c867a09dbe80c285f7f22"
KE_FILES = {  # KE release B043 and its registered consumer interface at af610c05
    "source.zip": KE_SOURCE, "roles.zip": KE_ROLES, "reviewed-relations.json": KE_REVIEWED,
    "tools/mcdm-use/ke_consume.py": "770ef1e8b1edc13123c628d70ee27981d912287b4d9a67320054c8bcffcca29b",
    "tools/mcdm-use/search_r04.py": "933635311dfdb3ab2bef1b11d733e3cba581074aee307226806262aa620640e5",
    "tools/mcdm-use/check_relation_candidates.py": "11cafae627eb10bc91e64f8af0bba8b6d4e2fade8433cf852e2b66447dd439ec",
    "tools/mcdm-use/compose_r04.py": "71548bac41e02a88e0c76af4d5a9000a62e8d6d479c00aa89f9ed087b421ad36",
    "tools/mcdm-use/export_consumer_supply.py": "760bf77dbb25d5474dbc72e42aad35ffc702d1c144487632afa0009a4032e17f"}
MAX_GAPS, MAX_PICKS, MAX_FOUND, MAX_MORE = 3, 6, 4, 3

NEED = '''上面有委托和作品，还有一份专业知识目录。这一步不写判断。重新看一遍作品，再决定要不要去找知识。

从作品、任务和情境出发，看有什么还没有看懂、看全，或值得再想。它可能是一样说不清来处的好，一层没理解的关系，一个左右价值却容易忽略的条件，一件判断需要而材料没有给出的事实，一处矛盾，一个值得发展的方向，也可能是别的。这些只是举例，不必逐项去找。

目录里只有标题，标题沾边不是理由，标题里没有也不等于没有，写下的疑问会另拿去查正文。要找事实，把地点、对象、年代、事件的名字写进去。已经清楚的道理，不必再找一篇来印证。

取与不取都是正常的结果。没有值得找的，decision 写 decline；有，写 use。最多三处，点名的编号合计最多六个，超出的不会送来。

只回一个 JSON 对象：
{"decision": "use 或 decline", "reason": "一两句话", "gaps": [{"question": "想弄明白什么", "where": "作品、任务或情境的哪一处", "would_change": "弄明白以后，理解或判断可能有什么不同", "ids": ["目录里的编号，没有就空着"], "search": "用一句专业的话写出要找的事实、关系或机制，10 到 40 字"}]}'''
READ = '''上面有你写好的判断、重新看作品时留下的疑问，和取来的知识。这一步让知识、作品和判断互相对照，还不改判断。原文有的是你按标题挑的，有的是按疑问从正文里检索来的，都可能用不上。疑问只是入口，疑问以外的收获一样算。

知识可以给出你不知道的事实，揭示一层关系和它成立的缘故，改变你对作品价值和整体意义的理解，指出判断里的盲区，打开新的取舍或发展方向，也可以推翻原来的判断；不止这些，也不必每篇都有。几篇合起来才说得通的，就合起来用。

原文不是定论。它讲的多是一般情形，也可能有错：看它成立的条件这里具不具备；它和作品、和别的原文说法不同时，看哪一边站得住。原文给的事实，要写明了来源，并且能认出说的就是眼前这件东西或它的处境，才当事实用；作品上看不出来的，照实说看不出来。只是给原来的判断换个说法、添个论据，不算发现。

若有一处要靠“通向别处的关系”里另一篇原文才能定，把编号写进 more（至多三个），这一次先不交发现；否则 more 留空。

只回一个 JSON 对象：
{"more": [], "findings": [{"finding": "看明白了什么", "where": "作品、任务或情境的哪一处", "basis": ["编号，或 编号→编号"], "condition": "凭什么在这里成立", "standing": "哪些是看到的，哪些是原文给的事实（写原文所引的来源，不写编号），哪些是推断，哪些还待验证", "effect": "它给判断带来什么，用自己的话写", "changes": "原判断哪里应怎样变；原来没有的，写新增什么", "reach": "动到哪里：理解、选择、理由、修法、发展方向、整个判断，或别的"}], "rejected": [{"id": "编号", "why": "为什么不用"}]}
没有发现，findings 就空着。'''
REVISE = '''上面有你原来的判断，每段前面标了段号，还有事后得到的几处发现。回到作品、任务和写明了来源的事实，逐条核对，站不住的丢掉。

只有让判断真的更好，才用：看见了重要的新价值，原因解释得更准，取舍更清楚，修法或发展方向更对，或者纠正了错处。不一定要改变选择。只是多了术语、论据或篇幅的，不用。新看到的不因为新就更重；没有被推翻的理由，仍然留在原来的位置上；已经定下的，不退回待测。

发现若推翻了原判断的根基，就重新判断，受影响的段都重写；整篇都要重来时，第一段写新的全文，其余各段空着。根基没有动，就只改该改的地方。

只交要改的段，没有交的段会原样保留。要改的段写出整段新文，放回原处和前后接得上；别处因此说不通、重复或自相矛盾的，也一并改。原来没有的内容，写进最合适的一段。用到作品上看不出来的事实，写明来自哪里，和看到的、推断的分开。新文里不写段号，也不提发现、编号和查证的经过，读的人没有见过前一稿。发现说的若是原判断已有的意思，就不改；一条都不值得用，edits 就空着。

只回一个 JSON 对象：
{"edits": [{"paragraph": 段号, "new": "整段新文，要删去这段就空着", "findings": [因为哪几条发现而改], "left_out": "这几条发现里没有采用的部分和原因，全用了就空着"}], "dropped": [{"n": 发现的序号, "why": "为什么不用"}], "choice_changed": true 或 false}'''


class KeUnavailable(ValueError):
    """The approved KE release is not present here or is not the pinned one."""


class StepFailed(ValueError):
    """A model or KE call did not return a usable result."""


def ke_home() -> Path:
    home = Path(os.environ.get("E1_KE_HOME", ""))
    if not os.environ.get("E1_KE_HOME") or not home.is_dir():
        raise KeUnavailable("E1_KE_HOME does not name an approved KE release directory")
    for name, digest in KE_FILES.items():
        path = home / name
        if not path.is_file() or sha(path.read_bytes()) != digest:
            raise KeUnavailable("KE release file is missing or not the pinned version: " + name)
    return home


def ke(home: Path, command: str, *args) -> str:
    """One call of the registered KE interface."""
    line = [sys.executable, "-B", "-s", str(home / "tools/mcdm-use/ke_consume.py"), command, "--no-joint",
            "--source", str(home / "source.zip"), "--source-sha256", KE_SOURCE, *map(str, args)]
    try:
        done = subprocess.run(line, capture_output=True, text=True, timeout=120,
                              env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StepFailed(f"KE {command}: {exc}") from exc
    if done.returncode:
        raise StepFailed(f"KE {command}: {done.stderr.strip()[-400:]}")
    return done.stdout


def parse_object(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    try:
        value = json.loads(text[start:end + 1], strict=False)
    except json.JSONDecodeError as exc:
        raise StepFailed("reply is not the requested JSON object") from exc
    if not isinstance(value, dict):
        raise StepFailed("reply is not the requested JSON object")
    return value


def rows(value, *text_fields) -> list:
    """Only well-formed entries of a model-written list."""
    return [r for r in value if isinstance(r, dict) and all(isinstance(r.get(f), str) and r[f].strip() for f in text_fields)
            ] if isinstance(value, list) else []


def names(value) -> list:
    return list(dict.fromkeys(v.strip() for v in value if isinstance(v, str))) if isinstance(value, list) else []


def check_need(reply: str) -> dict:
    need = parse_object(reply)
    if need.get("decision") not in ("use", "decline") or not isinstance(need.get("reason"), str):
        raise StepFailed("knowledge decision is missing or unknown")
    need["gaps"] = rows(need.get("gaps"), "question", "where", "would_change")[:MAX_GAPS]
    if need["decision"] == "use" and not need["gaps"]:
        raise StepFailed("knowledge requested without naming what is undecided")
    return need


def check_read(reply: str) -> dict:
    read = parse_object(reply)
    if not isinstance(read.get("findings", []), list):
        raise StepFailed("findings must be a list")
    return {"more": names(read.get("more")), "rejected": rows(read.get("rejected"), "id", "why"),
            "findings": rows(read.get("findings"), "finding", "where", "condition", "changes")}


def check_revision(reply: str, paragraphs: list, findings: list) -> dict:
    """The model names paragraphs to replace and why; the program replaces them, so the record is the change itself."""
    record = parse_object(reply)
    if not isinstance(record.get("edits"), list) or not isinstance(record.get("choice_changed"), bool):
        raise StepFailed("revision record is incomplete")
    after, edits = list(paragraphs), []
    for edit in record["edits"]:
        place, new, why = (edit.get(k) for k in ("paragraph", "new", "findings")) if isinstance(edit, dict) else (None,) * 3
        if type(place) is not int or not 1 <= place <= len(paragraphs) or place in [e["paragraph"] for e in edits] \
                or not isinstance(new, str) or not isinstance(why, list) or not why \
                or not all(type(n) is int and 1 <= n <= len(findings) for n in why):
            raise StepFailed("an edit does not name one paragraph and the findings behind it")
        if new.strip() == paragraphs[place - 1]:
            continue
        after[place - 1] = new.strip()
        edits.append({"paragraph": place, "before": paragraphs[place - 1], "after": new.strip(), "findings": why,
                      "basis": list(dict.fromkeys(b for n in why for b in findings[n - 1]["basis"])),
                      "left_out": edit.get("left_out", "")})
    answer = "\n\n".join(p for p in after if p)
    if not answer:
        raise StepFailed("revision removes the whole answer")
    return {"answer": answer, "edits": edits, "dropped": rows(record.get("dropped"), "why"),
            "choice_changed": bool(edits) and record["choice_changed"]}


def fetch(home: Path, folder: Path, picked: list, found: list):
    """Complete texts through KE-CONSUME-2 plus the released relations that touch them, frozen for replay."""
    folder.mkdir(parents=True)
    ids = list(dict.fromkeys(picked + found))
    write_json(folder / "selection.json", {"source_sha256": KE_SOURCE, "seeds": ids, "groups": []})
    ke(home, "consume", "--selection", folder / "selection.json", "--limit", len(ids),
       "--roles", home / "roles.zip", "--roles-sha256", KE_ROLES,
       "--reviewed-relation-delta", home / "reviewed-relations.json", "--reviewed-relation-sha256", KE_REVIEWED,
       "--output", folder / "package.zip")
    with zipfile.ZipFile(folder / "package.zip") as package:
        supply = package.read("supply.json")
    (folder / "supply.json").write_bytes(supply)
    atoms = json.loads(supply)["atoms"]
    relations = json.loads(ke(home, "relations", "--ids", *ids))["relations"]
    titles = catalog_titles(ke(home, "catalog", "--markdown"))
    line = lambda r: f"- {r['from']}《{titles[r['from']]}》→{r['to']}《{titles[r['to']]}》：{r['meaning']}"
    inside = [r for r in relations if r["from"] in atoms and r["to"] in atoms]
    beyond = [r for r in relations if r not in inside and {r["from"], r["to"]} & set(picked or ids)]
    text = "\n\n".join(a["text"].strip() for a in atoms.values())
    links = "\n".join(map(line, inside)) or "（没有）"
    onward = "\n".join(map(line, beyond)) or "（没有）"
    # What the model reads is what is frozen: the same files feed step 3 and a fixed-supply replay.
    sections, replay = [("取来的专业原文", text, "ke-texts", "texts.md", "KE-CONSUME-2"),
                        ("这些原文之间的关系", links, "ke-relations", "relations.md", "KE relations"),
                        ("通向别处的关系", onward, "ke-onward", "onward.md", "KE relations")], []
    for _, body, name, path, source in sections:
        (folder / path).write_text(body + "\n", encoding="utf-8")
        replay.append({"id": name, "path": path, "version": "KE B043", "source": source,
                       "sha256": sha((folder / path).read_bytes())})
    write_json(folder / "resources.json", replay)
    seen = {f"{r['from']}→{r['to']}" for r in inside + beyond}
    return set(atoms) | seen, {r["to"] for r in beyond} | {r["from"] for r in beyond}, [v[:2] for v in sections], {
        "ids": sorted(atoms), "chosen_from_catalog": picked, "found_by_text": [i for i in found if i not in picked],
        "supply_sha256": sha(supply), "supply_bytes": len(supply),
        "relations_supplied": len(inside), "relations_listed": len(beyond), "replay": f"{folder.name}/resources.json"}


def catalog_titles(markdown: str) -> dict:
    return dict(re.findall(r"(?m)^- (\S+) (.+)$", markdown))


def e1(request: Path, out: Path, *, kernel: bool = True, kernel_path: Path | None = None, model: str | None = None,
       effort: str | None = None, timeout: float = 900, retain_session: bool = False):
    """The complete function. The first judgment is condition C (or A without K); knowledge may only revise it."""
    request, out = Path(request).resolve(), Path(out).resolve()
    require(not out.exists(), "output directory already exists; use a new directory")
    require(kernel or kernel_path is None, "a kernel path contradicts running without the kernel")
    steps, began = [], time.monotonic()
    loaded = load(request, "C" if kernel else "A", kernel_path)
    out.mkdir(parents=True, mode=0o700)  # works, answers and KE texts below are readable by this user only

    def step(name, check=str.strip, extra=(), ask=""):
        problem = None
        for attempt in (name, name + "-retry"):
            stage(loaded, out / attempt, extra=extra, ask=ask)
            receipt = run(out / attempt, model, timeout, effort, retain_session=retain_session)
            steps.append({"step": attempt, "transport_result": receipt["transport_result"], "error": receipt["error"],
                          "seconds": receipt["elapsed_seconds"], "usage": receipt["observed"]["usage"],
                          "session_ids": receipt["observed"]["session_ids"]})
            if receipt["error"] == "INTERRUPTED":
                raise KeyboardInterrupt
            if receipt["transport_result"] != "PASS":
                problem = StepFailed(name + ": model call failed")
                continue
            try:
                return check((out / attempt / "answer.md").read_text(encoding="utf-8"))
            except StepFailed as exc:
                problem, steps[-1]["error"] = exc, str(exc)
        raise problem

    first = step("1-judge")
    answer, knowledge = first, {}
    try:
        home = ke_home()
        catalog = ke(home, "catalog", "--markdown")
        titles = catalog_titles(catalog)
        mine = ("你已经写好的判断", first)
        need = step("2-need", check_need, [("专业知识目录", catalog[catalog.index("## 基础原子"):])], NEED)  # without the first judgment
        knowledge = {"decision": need["decision"], "reason": need["reason"], "gaps": need["gaps"]}
        if need["decision"] != "use":
            knowledge["status"] = "DECLINED"
        else:
            asked = [i for g in need["gaps"] for i in names(g.get("ids"))]
            picked = [i for i in dict.fromkeys(asked) if i in titles][:MAX_PICKS]
            knowledge["unknown_ids"] = [i for i in asked if i not in titles]
            facets = [g["search"] for g in need["gaps"] if isinstance(g.get("search"), str) and g["search"].strip()]
            (out / "query.txt").write_text("\n".join(g["question"] for g in need["gaps"]), encoding="utf-8")
            write_json(out / "facets.json", facets)
            plan = json.loads(ke(home, "activate", "--query", out / "query.txt", "--facets", out / "facets.json",
                                 "--limit", MAX_FOUND, "--max-groups", 0))["plan"]
            found, knowledge["supplies"] = plan["seeds"], []
            doubts = ("留下的疑问", encoded([{k: g[k] for k in ("question", "where", "would_change")}
                                         for g in need["gaps"]]).decode("utf-8"))
            read, allowed = {"findings": [], "rejected": []}, set()
            for turn in (1, 2) if picked or found else ():
                allowed, onward, sections, supply = fetch(home, out / f"supply-{turn}", picked, found)
                knowledge["supplies"].append(supply)
                read = step(f"3-read-{turn}", check_read, [mine, doubts, *sections], READ)
                more = [i for i in read["more"] if i in onward and i not in supply["ids"]][:MAX_MORE]
                if turn == 2 or not more or read["findings"]:
                    break
                picked = picked + more
            grounded, ungrounded = [], []
            for finding in read["findings"]:
                cited = names(finding.get("basis"))
                finding["basis"] = [i for i in cited if i in allowed]
                finding["basis_not_supplied"] = [i for i in cited if i not in allowed]
                (grounded if finding["basis"] else ungrounded).append(finding)
            spoken = {i for f in grounded for b in f["basis"] for i in b.split("→")} | {r["id"] for r in read["rejected"]}
            knowledge.update(rejected=read["rejected"], findings=grounded, ungrounded=ungrounded, unexplained=[
                i for i in (knowledge["supplies"][-1]["ids"] if knowledge["supplies"] else []) if i not in spoken])
            knowledge["status"] = "READ_NOT_USED" if knowledge["supplies"] else "NO_MATCH"
            if grounded:
                listing = encoded([{"n": n, **{k: f[k] for k in ("finding", "where", "condition", "standing", "changes", "effect", "reach") if k in f}}
                                   for n, f in enumerate(grounded, 1)]).decode("utf-8")
                paragraphs = re.split(r"\n\s*\n", first)
                numbered = "\n\n".join(f"[{n}] {p}" for n, p in enumerate(paragraphs, 1))
                revision = step("4-revise", lambda reply: check_revision(reply, paragraphs, grounded),
                                [("你已经写好的判断", numbered), ("事后得到的发现", listing)], REVISE)
                revised = revision.pop("answer")
                knowledge.update(revision)
                if revision["edits"]:
                    answer, knowledge["status"] = revised, "USED"
    except KeUnavailable as exc:
        knowledge.update(status="UNAVAILABLE", error=str(exc))
    except (StepFailed, OSError, ValueError, KeyError) as exc:
        knowledge.update(status="CALL_FAILED", error=f"{type(exc).__name__}: {exc}")
    (out / "answer.md").write_text(answer + "\n", encoding="utf-8")
    record = {"schema": "E1_J_FUNCTION_1", "runner_version": VERSION, "runner_sha256": loaded["runner_sha256"],
              "request_sha256": loaded["request_sha256"],
              "materials": {m[0]["id"]: m[0]["sha256"] for m in loaded["materials"]},
              "kernel_sha256": sha(loaded["kernel_data"]) if kernel else None,
              "answer_sha256": sha((out / "answer.md").read_bytes()),
              "answer_is_first_judgment": answer == first, "knowledge": knowledge, "steps": steps,
              "seconds": round(time.monotonic() - began, 1), "requested_model": model or "gpt-6.2-sol",
              "requested_effort": effort or "high", "model_identity_result": "NOT_VERIFIED",
              "professional_quality": "NOT_VERIFIED", "knowledge_gain": "NOT_VERIFIED"}
    write_json(out / "record.json", record)
    return record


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
    run_parser.add_argument("--timeout", type=float, default=900)
    e1_parser = sub.add_parser("e1", help="the complete function: K plus its own use, or refusal, of KE")
    e1_parser.add_argument("request", type=Path)
    e1_parser.add_argument("--out", required=True, type=Path)
    e1_parser.add_argument("--no-kernel", action="store_true", help="native model with the same autonomous knowledge path")
    e1_parser.add_argument("--kernel", type=Path)
    for option in ("--model", "--effort"):
        e1_parser.add_argument(option)
    e1_parser.add_argument("--timeout", type=float, default=900)
    e1_parser.add_argument("--retain-session", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.operation == "e1":
            result = e1(args.request, args.out, kernel=not args.no_kernel, kernel_path=args.kernel, model=args.model,
                        effort=args.effort, timeout=args.timeout, retain_session=args.retain_session)
        elif args.operation == "prepare":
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
