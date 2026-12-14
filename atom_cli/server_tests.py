"""The checks that the command line runs against an Atom Server (`atom test ...`) and their evidence."""

from __future__ import annotations

import hashlib
import json
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from atom_capabilities.atom_server import AtomClient, AtomClientError, DEFAULT_MODEL, MIN_SERVER_VERSION, decide, extract, generate_code, generate_image, generate_text
from atom_cli.settings import CLIENT_VERSION, factory_root
from atom_media.composition import _write_json, generate_image_to_motion


TEST_PROFILES = {
    "quick": {
        "description": "small text and image checks; no GPU video generation",
        "image": {"width": 256, "height": 256, "steps": 4},
    },
    "benchmark": {
        "description": "image-focused benchmark; no GPU video generation",
        "image": {"width": 1024, "height": 576, "steps": 12},
    },
}


TEST_IMAGE_PROMPT = (
    "Create a cinematic 16:9 photorealistic travel-film still. A lone mountaineer in a vivid vermilion jacket stands on the right third of a knife-edge Himalayan ridge, seen from behind, looking toward a vast snow-covered summit. "
    "Jagged ice and wind-carved snow frame the foreground; a short line of prayer flags crosses the middle distance; layered peaks and a sea of clouds recede into atmospheric haze. "
    "Amber sunrise light strikes the summit while the valley stays deep blue. Show crisp ice texture, a clear subject silhouette, strong foreground-to-background depth, natural cinematic color, and open sky in the upper left. "
    "Photorealistic editorial photography. Keep the frame free of writing, letter shapes, numbers, signage, graphics, logos, and watermarks. No extra people."
)


def run_prompt_to_motion_test(client: AtomClient, output_dir: Path) -> dict[str, Any]:
    """Prove the two-Skill prompt-to-image then image-to-motion pipeline."""
    started = time.monotonic()
    run_dir = output_dir / "run-1"
    generated = generate_image(client, TEST_IMAGE_PROMPT, run_dir / "image.png", 1024, 576, 12)
    result = generate_image_to_motion(Path(generated["file"]), run_dir / "video.mp4")
    manifest = {
        "schema": "atom.skill.test/v1",
        "result": "passed",
        "pipeline": ["prompt-to-image", "image-to-motion"],
        "artifacts": {"image": result["image"], "video": result["video"]},
        "provenance": {"image_skill": "prompt-to-image", "image_profile": generated.get("profile"), **result["provenance"]},
        "elapsed_ms": round((time.monotonic() - started) * 1000),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {**manifest, "manifest_file": str(manifest_path)}


def otlp_attribute(key: str, value: Any) -> dict[str, Any]:
    if isinstance(value, bool): encoded = {"boolValue": value}
    elif isinstance(value, int): encoded = {"intValue": str(value)}
    elif isinstance(value, float): encoded = {"doubleValue": value}
    else: encoded = {"stringValue": str(value)}
    return {"key": key, "value": encoded}


def trace_span(trace_id: str, span_id: str, parent_span_id: str, name: str, start_ns: int, end_ns: int, attributes: dict[str, Any], error: Optional[Exception] = None) -> dict[str, Any]:
    if error:
        attributes = {**attributes, "error.type": type(error).__name__, "error.message": str(error)}
    return {
        "traceId": trace_id, "spanId": span_id, "parentSpanId": parent_span_id, "name": name, "kind": 3,
        "startTimeUnixNano": str(start_ns), "endTimeUnixNano": str(end_ns),
        "attributes": [otlp_attribute(key, value) for key, value in attributes.items()],
        "status": {"code": 2 if error else 1, "message": str(error) if error else ""},
    }


def write_test_trace(output_dir: Path, trace_id: str, root_span_id: str, started_ns: int, ended_ns: int, profile_name: str, client: AtomClient, spans: list[dict[str, Any]], error: Optional[Exception] = None) -> Path:
    base_url = getattr(client, "base_url", "")
    endpoint = urllib.parse.urlparse(base_url if isinstance(base_url, str) else "")
    root_attributes = {
        "gen_ai.provider.name": "atom", "gen_ai.operation.name": "skill-test", "atom.test.profile": profile_name,
        "atom.result": "failed" if error else "passed", "server.address": endpoint.hostname or "", "server.port": endpoint.port or 80,
    }
    root = trace_span(trace_id, root_span_id, "", "atom.test", started_ns, ended_ns, root_attributes, error)
    document = {
        "resourceSpans": [{
            "resource": {"attributes": [otlp_attribute("service.name", "atom-cli"), otlp_attribute("service.version", CLIENT_VERSION)]},
            "scopeSpans": [{"scope": {"name": "atom.test", "version": "1.0"}, "spans": [root, *spans]}],
        }],
        "atom": {"trace_format": "otlp-json", "trace_id": trace_id, "profile": profile_name},
    }
    path = output_dir / "trace.json"
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return path


def artifact_metadata(path: Path, output_dir: Path) -> dict[str, Any]:
    resolved_path = path.resolve()
    resolved_output_dir = output_dir.resolve()
    return {
        "path": resolved_path.relative_to(resolved_output_dir).as_posix(),
        "bytes": resolved_path.stat().st_size,
        "sha256": hashlib.sha256(resolved_path.read_bytes()).hexdigest(),
    }


def write_test_manifest(output_dir: Path, report: dict[str, Any]) -> Path:
    runs = []
    for iteration in report["iterations"]:
        run_number = iteration["run"]
        run_dir = output_dir / f"run-{run_number}"
        runs.append({
            "id": f"run-{run_number}",
            "status": "passed" if all(check.get("passed") for check in iteration["checks"].values()) else "failed",
            "checks": iteration["checks"],
            "artifacts": {
                "image": artifact_metadata(run_dir / "image.png", output_dir),
            },
        })
    document = {
        "schema": "atom.test.manifest/v1",
        "result": report["result"],
        "profile": report["profile"],
        "runs": runs,
        "summary": report["summary"],
        "quality_scope": "deterministic_contract_checks_only",
        "total_elapsed_ms": report["total_elapsed_ms"],
        "trace": {"format": "otlp-json", "path": "trace.json", "trace_id": report["trace_id"]},
    }
    path = output_dir / "manifest.json"
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return path


def write_test_failure_manifest(output_dir: Path, profile_name: str, trace_id: str, error: Exception) -> Path:
    document = {
        "schema": "atom.test.manifest/v1",
        "result": "failed",
        "profile": profile_name,
        "runs": [],
        "error": {"type": type(error).__name__, "message": str(error)},
        "trace": {"format": "otlp-json", "path": "trace.json", "trace_id": trace_id},
    }
    path = output_dir / "manifest.json"
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return path


def preflight_skill_test(client: AtomClient) -> None:
    status = client.require("GET", "/status")
    server = status.get("server", {}) if isinstance(status, dict) else {}
    server_version = server.get("version") if isinstance(server, dict) else None
    try:
        installed_version = tuple(int(part) for part in str(server_version).split("."))
        minimum_version = tuple(int(part) for part in MIN_SERVER_VERSION.split("."))
    except ValueError:
        installed_version = ()
        minimum_version = tuple(int(part) for part in MIN_SERVER_VERSION.split("."))
    if installed_version < minimum_version:
        raise AtomClientError(f"Atom server {server_version or 'unknown'} is too old for remote Skills. Install server {MIN_SERVER_VERSION} on Windows, then run atom start.")

    capabilities = status.get("capabilities", {}) if isinstance(status, dict) else {}
    required_capabilities = ("text", "code", "decision", "extraction", "image")
    blocked = [name.replace("_", "-") for name in required_capabilities if capabilities.get(name) not in ("ready", "idle")]  # idle: stopped to free the GPU, started by the first request
    if blocked:
        raise AtomClientError("Skills are not ready: " + ", ".join(blocked) + ". Run atom start on the Windows server, then check atom status.")


def artifact_trace_attributes(result: dict[str, Any]) -> dict[str, Any]:
    attributes: dict[str, Any] = {}
    output = result.get("output") if isinstance(result.get("output"), dict) else {}
    if isinstance(output.get("text"), str):
        attributes["gen_ai.output.messages"] = output["text"]
    if isinstance(result.get("decisions"), dict):
        attributes["atom.response.decisions"] = json.dumps(result["decisions"], ensure_ascii=False, sort_keys=True)
        usage = result["decisions"].get("usage")
        if isinstance(usage, dict):
            attributes["atom.usage.raw"] = json.dumps(usage, ensure_ascii=False, sort_keys=True)
            positive = 0
            supplied = 0
            for source, target in (("input_tokens", "gen_ai.usage.input_tokens"), ("output_tokens", "gen_ai.usage.output_tokens")):
                value = usage.get(source)
                if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                    supplied += 1
                    if value > 0:
                        attributes[target] = value
                        positive += 1
            attributes["atom.usage.status"] = "reported" if supplied == 2 and positive == 2 else "partial" if positive else "zero_reported"
            if isinstance(usage.get("source"), str):
                attributes["atom.usage.source"] = usage["source"]
        else:
            attributes["atom.usage.status"] = "unavailable"
    if isinstance(output.get("data"), (dict, list)):
        attributes["atom.response.extraction"] = json.dumps(output["data"], ensure_ascii=False, sort_keys=True)
    usage = result.get("usage")
    if isinstance(usage, dict):
        attributes["atom.usage.raw"] = json.dumps(usage, ensure_ascii=False, sort_keys=True)
        positive = 0
        supplied = 0
        for source, target in (("prompt_tokens", "gen_ai.usage.input_tokens"), ("completion_tokens", "gen_ai.usage.output_tokens"), ("total_tokens", "gen_ai.usage.total_tokens")):
            value = usage.get(source)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                supplied += 1
                if value > 0:
                    attributes[target] = value
                    positive += 1
        attributes["atom.usage.status"] = "reported" if supplied == 3 and positive == 3 else "partial" if positive else "zero_reported"
        if isinstance(usage.get("source"), str):
            attributes["atom.usage.source"] = usage["source"]
        performance = usage.get("performance") if isinstance(usage.get("performance"), dict) else {}
        if isinstance(performance.get("server_elapsed_ms"), int):
            attributes["atom.server.elapsed_ms"] = performance["server_elapsed_ms"]
        if isinstance(performance.get("gpu"), dict):
            attributes["atom.gpu.metrics"] = json.dumps(performance["gpu"], ensure_ascii=False, sort_keys=True)
        timings = usage.get("runtime_timings") if isinstance(usage.get("runtime_timings"), dict) else {}
        for source, target in (("prompt_per_second", "atom.performance.prompt_tokens_per_second"), ("predicted_per_second", "atom.performance.output_tokens_per_second")):
            if isinstance(timings.get(source), (int, float)):
                attributes[target] = timings[source]
        if timings:
            attributes["atom.performance.runtime_timings"] = json.dumps(timings, sort_keys=True)
    elif not isinstance(result.get("decisions"), dict):
        attributes["atom.usage.status"] = "unavailable"
    if isinstance(result.get("model"), str): attributes["gen_ai.response.model"] = result["model"]
    if isinstance(result.get("profile"), str): attributes["gen_ai.response.model"] = result["profile"]
    if isinstance(result.get("seed"), int): attributes["atom.image.seed"] = result["seed"]
    if isinstance(result.get("resolved_seed"), int): attributes["atom.image.resolved_seed"] = result["resolved_seed"]
    execution = result.get("execution") if isinstance(result.get("execution"), dict) else {}
    if isinstance(execution.get("elapsed_ms"), int): attributes["atom.server.elapsed_ms"] = execution["elapsed_ms"]
    if isinstance(execution.get("backend"), str): attributes["atom.execution.backend"] = execution["backend"]
    if isinstance(execution.get("gpu"), dict):
        attributes["atom.gpu.metrics"] = json.dumps(execution["gpu"], ensure_ascii=False, sort_keys=True)
    if isinstance(execution.get("resource_policy"), dict):
        attributes["atom.gpu.resource_policy"] = json.dumps(execution["resource_policy"], ensure_ascii=False, sort_keys=True)
    input_image = result.get("input_image") if isinstance(result.get("input_image"), dict) else None
    if input_image:
        attributes["atom.video.input_image.path"] = input_image.get("path", "")
        attributes["atom.video.input_image.bytes"] = input_image.get("bytes", 0)
        attributes["atom.video.input_image.sha256"] = input_image.get("sha256", "")
        attributes["atom.video.input_image.mime_type"] = input_image.get("mime_type", "")
    file_name = result.get("file")
    if isinstance(file_name, str):
        artifact = Path(file_name)
        if artifact.is_file():
            attributes["atom.output.path"] = str(artifact)
            attributes["atom.output.bytes"] = artifact.stat().st_size
            attributes["atom.output.sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
    return attributes


def gpu_response_record(
    output_dir: Path,
    run_number: int,
    capability: str,
    prompt: str,
    result: Optional[dict[str, Any]],
    status: str,
    elapsed_ms: int,
    *,
    model: Optional[str] = None,
    parameters: Optional[dict[str, Any]] = None,
    error: Optional[str] = None,
) -> dict[str, Any]:
    """Build a portable benchmark record without embedding image bytes."""
    response = dict(result) if isinstance(result, dict) else None
    artifact = None
    if response and isinstance(response.get("file"), str):
        path = Path(response["file"]).expanduser().resolve()
        if path.is_file():
            try:
                relative_path = path.relative_to(output_dir.resolve())
            except ValueError as exception:
                raise AtomClientError("GPU test response artifacts must remain inside the output directory") from exception
            artifact = artifact_metadata(path, output_dir)
            response["file"] = relative_path.as_posix()
            response["artifact"] = artifact
    usage = response.get("usage") if response and isinstance(response.get("usage"), dict) else None
    if response and isinstance(response.get("decisions"), dict):
        usage = response["decisions"].get("usage") if isinstance(response["decisions"].get("usage"), dict) else None
    usage_status = artifact_trace_attributes(result or {}).get("atom.usage.status", "unavailable")
    return {
        "run": run_number,
        "capability": capability,
        "status": status,
        "elapsed_ms": elapsed_ms,
        "model": {"requested": model, "returned": (result or {}).get("model") or (result or {}).get("profile")},
        "input": {"messages": prompt},
        "parameters": parameters or {},
        "output": response,
        "usage": {"status": usage_status, "reported": usage},
        "artifact": artifact,
        **({"error": error} if error else {}),
    }


def evaluate_test_output(capability: str, result: dict[str, Any]) -> dict[str, Any]:
    """Apply deterministic contract checks; this does not score subjective quality."""
    checks: dict[str, Any] = {}
    if capability in ("text", "code"):
        value = result.get("output", {}).get("text") if isinstance(result.get("output"), dict) else None
        checks["nonempty_text"] = isinstance(value, str) and bool(value.strip())
        if capability == "text":
            normalized = value.lower() if isinstance(value, str) else ""
            bullets = [line for line in normalized.splitlines() if line.strip().startswith(("- ", "* ", "• "))]
            checks["three_bullet_summary"] = len(bullets) >= 3
            checks["duration_preserved"] = "12" in normalized and ("minute" in normalized or "min" in normalized)
            checks["payment_impact_preserved"] = bool(re.search(r"\b8\s*%", normalized) or "8 percent" in normalized or "eight percent" in normalized) and "payment" in normalized
            # Accept common inflections and faithful paraphrases (for example,
            # "retries restored most orders"). This is a factual-preservation
            # check, not a required phrase match.
            checks["recovery_preserved"] = (
                ("retr" in normalized or "recover" in normalized or "restor" in normalized)
                and ("most" in normalized or "majority" in normalized)
            )
            checks["no_data_loss_preserved"] = "data" in normalized and ("no" in normalized or "not" in normalized) and ("lost" in normalized or "loss" in normalized)
        if capability == "code":
            import ast
            source = value.strip() if isinstance(value, str) else ""
            if source.startswith("```"):
                source = source.split("\n", 1)[-1].rsplit("```", 1)[0]
            source = source.strip()
            try:
                tree = ast.parse(source)
                functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "square"]
                checks["valid_python"] = True
                function = functions[0] if functions else None
                checks["defines_square_function"] = function is not None and len(function.args.args) == 1 and function.args.args[0].arg == "number"
                checks["has_type_hint"] = bool(function and function.returns and function.args.args[0].annotation)
                checks["has_docstring"] = bool(function and function.body and isinstance(function.body[0], ast.Expr) and isinstance(function.body[0].value, ast.Constant) and isinstance(function.body[0].value.value, str))
                expression = function.body[-1].value if function and function.body and isinstance(function.body[-1], ast.Return) else None
                multiplies_argument = isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Mult) and isinstance(expression.left, ast.Name) and expression.left.id == "number" and isinstance(expression.right, ast.Name) and expression.right.id == "number"
                squares_argument = isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Pow) and isinstance(expression.left, ast.Name) and expression.left.id == "number" and isinstance(expression.right, ast.Constant) and expression.right.value == 2
                checks["square_expression"] = multiplies_argument or squares_argument
                def evaluate(node: ast.AST, number: int | float) -> int | float:
                    if isinstance(node, ast.Name) and node.id == "number": return number
                    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)): return node.value
                    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult): return evaluate(node.left, number) * evaluate(node.right, number)
                    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow) and isinstance(node.left, ast.Name) and node.left.id == "number" and isinstance(node.right, ast.Constant) and node.right.value == 2: return number ** 2
                    raise ValueError("unsupported expression")
                checks["square_examples"] = checks["square_expression"] and all(evaluate(expression, number) == number * number for number in (4, 0, -3, 2.5))
            except Exception:
                checks["valid_python"] = False
                checks["defines_square_function"] = False
                checks["has_type_hint"] = False
                checks["has_docstring"] = False
                checks["square_expression"] = False
                checks["square_examples"] = False
    elif capability == "decision":
        decisions = result.get("decisions")
        checks["completed"] = result.get("status") == "completed"
        answers = decisions.get("answers") if isinstance(decisions, dict) else None
        answer = answers.get("refund") if isinstance(answers, dict) else None
        noul = answer.get("noul") if isinstance(answer, dict) and answer.get("type") == "noul" else None
        checks["refund_decision_present"] = isinstance(noul, (int, float)) and not isinstance(noul, bool) and 0.0 <= noul <= 1.0
        checks["refund_requested"] = isinstance(noul, (int, float)) and not isinstance(noul, bool) and noul >= 0.5
    elif capability == "extraction":
        data = result.get("output", {}).get("data") if isinstance(result.get("output"), dict) else None
        checks["completed"] = result.get("status") == "completed"
        checks["invoice_number"] = isinstance(data, dict) and str(data.get("invoice_number")) == "1042"
        checks["vendor"] = isinstance(data, dict) and str(data.get("vendor", "")).lower() == "acme"
        try:
            checks["total"] = float(data["total"]) == 85.0
        except (KeyError, TypeError, ValueError):
            checks["total"] = False
    elif capability in ("text_to_video", "image_to_video"):
        checks["profile_reported"] = isinstance(result.get("profile"), str) and bool(result.get("profile"))
        checks["artifact_written"] = bool(artifact_trace_attributes(result).get("atom.output.sha256"))
        if capability == "image_to_video":
            image = result.get("input_image")
            checks["input_image_recorded"] = isinstance(image, dict) and bool(image.get("sha256"))
        else:
            checks["text_conditioning"] = "input_image" not in result
    else:
        checks["artifact_written"] = bool(artifact_trace_attributes(result).get("atom.output.sha256"))
    return {"passed": all(checks.values()), "checks": checks}


def format_elapsed_ms(elapsed_ms: int | float) -> str:
    seconds = elapsed_ms / 1000
    if seconds < 1:
        return f"{round(elapsed_ms)} ms"
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes} min {seconds:02d} s"


def run_skill_test(client: AtomClient, output_dir: Path, runs: int = 3, progress: Optional[Callable[[str], None]] = None, profile_name: str = "quick") -> dict[str, Any]:
    if not 1 <= runs <= 10:
        raise AtomClientError("Skill test runs must be between 1 and 10")
    profile = TEST_PROFILES.get(profile_name)
    if not profile:
        raise AtomClientError("Skill test profile must be quick or benchmark")
    started = time.monotonic()
    started_ns = time.time_ns()
    output_dir.mkdir(parents=True, exist_ok=True)
    trace_id, root_span_id = uuid.uuid4().hex, uuid.uuid4().hex[:16]
    spans: list[dict[str, Any]] = []
    try:
        preflight_skill_test(client)
    except Exception as error:
        ended_ns = time.time_ns()
        write_test_trace(output_dir, trace_id, root_span_id, started_ns, ended_ns, profile_name, client, spans, error)
        write_test_failure_manifest(output_dir, profile_name, trace_id, error)
        raise

    def measure(capability: str, operation: Any, attributes: dict[str, Any], evaluator: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None) -> tuple[dict[str, Any], int, dict[str, Any]]:
        operation_started = time.monotonic()
        started_operation_ns = time.time_ns()
        result: Optional[dict[str, Any]] = None
        evaluation: Optional[dict[str, Any]] = None
        try:
            result = operation()
            evaluation = evaluator(result) if evaluator else {"passed": True, "checks": {"request_succeeded": True}}
            if not evaluation["passed"]:
                failed_checks = [name for name, passed in evaluation["checks"].items() if not passed]
                raise AtomClientError(f"{capability} output failed deterministic validation: {', '.join(failed_checks)}")
        except Exception as error:
            ended_operation_ns = time.time_ns()
            failure_attributes = {**attributes, "atom.capability": capability, "atom.validation.status": "failed"}
            if evaluation is not None:
                failure_attributes["atom.validation.checks"] = json.dumps(evaluation.get("checks", {}), sort_keys=True)
            if result is not None:
                failure_attributes["gen_ai.output.messages"] = json.dumps(result, ensure_ascii=False, default=str)[:4096]
                if isinstance(result.get("model"), str):
                    failure_attributes["gen_ai.response.model"] = result["model"]
            spans.append(trace_span(trace_id, uuid.uuid4().hex[:16], root_span_id, f"gen_ai.{capability}", started_operation_ns, ended_operation_ns, failure_attributes, error))
            write_test_trace(output_dir, trace_id, root_span_id, started_ns, ended_operation_ns, profile_name, client, spans, error)
            write_test_failure_manifest(output_dir, profile_name, trace_id, error)
            raise
        ended_operation_ns = time.time_ns()
        elapsed_ms = round((time.monotonic() - operation_started) * 1000)
        spans.append(trace_span(trace_id, uuid.uuid4().hex[:16], root_span_id, f"gen_ai.{capability}", started_operation_ns, ended_operation_ns, {**attributes, "atom.capability": capability, "atom.elapsed_ms": elapsed_ms, "atom.validation.status": "passed", "atom.validation.checks": json.dumps(evaluation["checks"], sort_keys=True), **artifact_trace_attributes(result)}))
        return result, elapsed_ms, evaluation

    iterations = []
    for number in range(1, runs + 1):
        run_started = time.monotonic()
        run_dir = output_dir / f"run-{number}"
        if progress:
            progress(f"Run {number}/{runs}")
        text_prompt = "Summarize this incident in three concise bullet points: the checkout service failed for 12 minutes, 8% of payments were declined, retries recovered most orders, and no customer data was lost. Include the duration, payment impact, recovery, and data status."
        text_result, elapsed_ms, evaluation = measure("chat", lambda: generate_text(client, text_prompt), {"gen_ai.operation.name": "chat", "gen_ai.request.model": DEFAULT_MODEL, "gen_ai.input.messages": text_prompt, "atom.test.run": number}, lambda result: evaluate_test_output("text", result))
        text = text_result.get("output", {}).get("text")
        if not isinstance(text, str) or not text.strip():
            raise AtomClientError("Text check returned no output")
        checks = {"text": {"elapsed_ms": elapsed_ms, **evaluation}}
        if progress:
            progress(f"  Text generation passed  {format_elapsed_ms(elapsed_ms)}")

        code_prompt = "Return only Python code. Define square(number) for integers and floats. It must return number * number, include a type hint and a short docstring, and handle negative values correctly."
        code, elapsed_ms, evaluation = measure("chat", lambda: generate_code(client, code_prompt), {"gen_ai.operation.name": "chat", "gen_ai.request.model": DEFAULT_MODEL, "gen_ai.input.messages": code_prompt, "atom.test.run": number}, lambda result: evaluate_test_output("code", result))
        code_text = code.get("output", {}).get("text")
        checks["code"] = {"elapsed_ms": elapsed_ms, **evaluation}
        if progress:
            progress(f"  Code generation passed  {format_elapsed_ms(elapsed_ms)}")

        decision_state = "A customer says: I was charged twice for this order. Please refund the duplicate charge."
        decision_questions = {"refund": {"type": "noul", "instructions": "Is the customer asking for a refund?"}}
        decision, elapsed_ms, evaluation = measure(
            "decision",
            lambda: decide(client, decision_state, decision_questions),
            {"gen_ai.operation.name": "decision", "gen_ai.request.model": "d1-3b", "gen_ai.input.messages": json.dumps({"state": decision_state, "questions": decision_questions}, ensure_ascii=False, sort_keys=True), "atom.test.run": number},
            lambda result: evaluate_test_output("decision", result),
        )
        checks["decision"] = {"elapsed_ms": elapsed_ms, **evaluation}
        if progress:
            progress(f"  Decision        passed  {format_elapsed_ms(elapsed_ms)}")

        extraction_document = "Invoice 1042 from Acme, total $85.00."
        extraction_template = {"invoice_number": "string", "vendor": "string", "total": "number"}
        extraction, elapsed_ms, evaluation = measure("extract", lambda: extract(client, extraction_document, extraction_template), {"gen_ai.operation.name": "extract", "gen_ai.request.model": "nuextract-2.0-2b", "gen_ai.input.messages": json.dumps({"document": extraction_document, "template": extraction_template}, ensure_ascii=False, sort_keys=True), "atom.test.run": number}, lambda result: evaluate_test_output("extraction", result))
        checks["extraction"] = {"elapsed_ms": elapsed_ms, **evaluation}
        if progress:
            progress(f"  Extraction      passed  {format_elapsed_ms(elapsed_ms)}")

        image_workload = profile["image"]
        _, elapsed_ms, evaluation = measure("generate_image", lambda: generate_image(client, TEST_IMAGE_PROMPT, run_dir / "image.png", image_workload["width"], image_workload["height"], image_workload["steps"]), {"gen_ai.operation.name": "generate_image", "gen_ai.input.messages": TEST_IMAGE_PROMPT, "gen_ai.output.type": "image", "atom.test.run": number, "atom.image.width": image_workload["width"], "atom.image.height": image_workload["height"], "atom.sample.steps": image_workload["steps"]}, lambda result: evaluate_test_output("image", result))
        checks["image"] = {"elapsed_ms": elapsed_ms, **evaluation}
        if progress:
            progress(f"  Image           passed  {format_elapsed_ms(elapsed_ms)}")

        if progress:
            if number < runs:
                run_elapsed_ms = round((time.monotonic() - run_started) * 1000)
                progress(f"  Estimated remaining test time: {format_elapsed_ms(run_elapsed_ms * (runs - number))}")
        iterations.append({"run": number, "checks": checks})

    summary = {}
    for name in ("text", "code", "decision", "extraction", "image"):
        values = [run["checks"][name]["elapsed_ms"] for run in iterations]
        summary[name] = {"min_elapsed_ms": min(values), "median_elapsed_ms": round(statistics.median(values)), "max_elapsed_ms": max(values)}
    workloads = {
            "text": "incident summary preserves 4 facts in 3 bullets", "code": "Python function parsed and tested on 4, 0, -3, and 2.5", "decision": "System One noul probability returned", "extraction": "invoice fields match expected values",
        "image": f"Himalayan expedition film still, {image_workload['width']}x{image_workload['height']}, {image_workload['steps']} steps",
    }
    ended_ns = time.time_ns()
    trace_path = write_test_trace(output_dir, trace_id, root_span_id, started_ns, ended_ns, profile_name, client, spans)
    report = {"result": "passed", "profile": profile_name, "profile_description": profile["description"], "workloads": workloads, "runs": runs, "output_dir": str(output_dir), "trace_file": str(trace_path), "trace_id": trace_id, "total_elapsed_ms": round((time.monotonic() - started) * 1000), "summary": summary, "iterations": iterations}
    manifest_path = write_test_manifest(output_dir, report)
    report["manifest_file"] = str(manifest_path)
    return report


def skill_test_summary(report: dict[str, Any]) -> str:
    labels = {"text": "Text generation", "code": "Code generation", "decision": "Decision", "extraction": "Extraction", "image": "Image generation"}
    names = ("text", "code", "decision", "extraction", "image")
    title = "Inference benchmark passed" if report["profile"] == "benchmark" else "Inference validation passed"
    lines = ["", title, f"Profile: {report['profile']} ({report['profile_description']}).", f"Completed {report['runs']} runs in {format_elapsed_ms(report['total_elapsed_ms'])}.", ""]
    if report["runs"] == 1:
        lines.extend(["Single end-to-end measurement.", ""])
        for name in names:
            lines.append(f"  {labels[name]:<15} passed  {format_elapsed_ms(report['summary'][name]['median_elapsed_ms'])}")
        output_text = f"Test outputs: {report['output_dir']}/run-1"
    else:
        for name in names:
            timing = report["summary"][name]
            range_text = f"{format_elapsed_ms(timing['min_elapsed_ms'])}–{format_elapsed_ms(timing['max_elapsed_ms'])}"
            lines.append(f"  {labels[name]:<15} passed  median {format_elapsed_ms(timing['median_elapsed_ms'])}  range {range_text}")
        output_text = f"Test outputs: {report['output_dir']}/run-1 through run-{report['runs']}"
    lines.extend(["", output_text, f"Manifest: {report['manifest_file']}", f"Trace: {report['trace_file']}"])
    lines.append("Workloads: " + "; ".join(f"{name} {workload}" for name, workload in report["workloads"].items()))
    return "\n".join(lines)


GPU_TEST_IMAGE_PROMPTS = (
    "Editorial photograph of a small vineyard at dawn, a worker checking a soil sensor between green vine rows, warm side light, natural detail, documentary realism, no text.",
    "Premium product photograph of a brushed steel soil sensor resting beside dark vineyard earth, grape leaves in soft background, controlled studio-like natural light, realistic texture, no text.",
    "Wide documentary photograph of Chilean vineyard rows after light rain, mountains in distant haze, foreground leaves with water droplets, balanced natural color, no text.",
    "Close editorial photograph of hands adjusting a compact irrigation valve beside a vine trunk, authentic field work, crisp subject and layered background, no text.",
    "Landscape photograph of a vineyard at golden hour with irrigation lines visible between rows, quiet cinematic atmosphere, realistic foliage and soil, no text.",
)


def _outside_atom_checkout(output_dir: Path) -> Path:
    destination = output_dir.expanduser().resolve()
    repository = factory_root().resolve()
    try:
        destination.relative_to(repository)
    except ValueError:
        pass
    else:
        raise AtomClientError("GPU test outputs must be outside the Atom source checkout")
    if destination.exists():
        if not destination.is_dir():
            raise AtomClientError(f"GPU test output path must be a directory: {destination}")
        if any(destination.iterdir()):
            raise AtomClientError(f"GPU test output directory must be empty: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    return destination


def _snapshot_span(trace_id: str, parent_id: str, started_ns: int, ended_ns: int, name: str, system: dict[str, Any], error: Optional[Exception] = None) -> dict[str, Any]:
    gpu = system.get("gpu") if isinstance(system.get("gpu"), dict) else {}
    software = system.get("software") if isinstance(system.get("software"), dict) else {}
    llama = software.get("llama-server") if isinstance(software.get("llama-server"), dict) else {}
    acceleration = llama.get("acceleration") if isinstance(llama.get("acceleration"), dict) else {}
    bootstrap = system.get("bootstrap") if isinstance(system.get("bootstrap"), dict) else {}
    attributes = {
        "atom.gpu.snapshot": json.dumps(gpu, ensure_ascii=False, sort_keys=True),
        "atom.gpu.name": gpu.get("name") or "unavailable",
        "atom.gpu.available": bool(gpu.get("available")),
        "atom.gpu.process_attribution": gpu.get("process_attribution", "unavailable"),
        "atom.inference.acceleration": json.dumps(acceleration, ensure_ascii=False, sort_keys=True),
        "atom.bootstrap.status": bootstrap.get("status", "unknown"),
    }
    for key, value in (("atom.gpu.memory_total_mb", gpu.get("memory_total_mb")), ("atom.gpu.memory_free_mb", gpu.get("memory_free_mb")), ("atom.bootstrap.elapsed_ms", bootstrap.get("elapsed_ms"))):
        if isinstance(value, int) and not isinstance(value, bool):
            attributes[key] = value
    return trace_span(trace_id, uuid.uuid4().hex[:16], parent_id, name, started_ns, ended_ns, attributes, error)


def run_gpu_test(client: AtomClient, output_dir: Path, runs: int = 1, progress: Optional[Callable[[str], None]] = None) -> dict[str, Any]:
    if not 1 <= runs <= 5:
        raise AtomClientError("GPU diagnostic runs must be between 1 and 5")
    output_dir = _outside_atom_checkout(output_dir)
    started = time.monotonic()
    started_ns = time.time_ns()
    trace_id, root_span_id = uuid.uuid4().hex, uuid.uuid4().hex[:16]
    spans: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    response_records: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    responses_path = output_dir / "responses.json"
    response_archive = {"schema": "atom.test.gpu-responses/v1", "trace_id": trace_id, "records": response_records}
    _write_json(responses_path, response_archive)
    status = client.require("GET", "/status")
    system_before = client.require("GET", "/system")
    version = str((status.get("server") or {}).get("version", ""))
    try:
        if tuple(int(part) for part in version.split(".")) < (0, 4, 33):
            raise AtomClientError(f"atom test gpu needs Atom Server 0.4.33 or later; this node reports {version or 'unknown'}")
    except ValueError as error:
        raise AtomClientError(f"Atom Server returned an invalid version: {version!r}") from error
    try:
        preflight_skill_test(client)
    except Exception as error:
        spans.append(_snapshot_span(trace_id, root_span_id, started_ns, time.time_ns(), "atom.gpu.snapshot.before", system_before, error))
        ended_ns = time.time_ns()
        write_test_trace(output_dir, trace_id, root_span_id, started_ns, ended_ns, "gpu", client, spans, error)
        write_test_failure_manifest(output_dir, "gpu", trace_id, error)
        raise

    (output_dir / "system-before.json").write_text(json.dumps(system_before, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    spans.append(_snapshot_span(trace_id, root_span_id, started_ns, time.time_ns(), "atom.gpu.snapshot.before", system_before))

    def measure(run_number: int, name: str, prompt: str, operation: Callable[[], dict[str, Any]], evaluator: Callable[[dict[str, Any]], dict[str, Any]], extra: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        operation_started = time.monotonic()
        span_started = time.time_ns()
        attributes = {
            "atom.test.run": run_number, "atom.capability": name,
            "gen_ai.input.messages": prompt, "gen_ai.operation.name": name,
            **(extra or {}),
        }
        requested_model = (extra or {}).get("gen_ai.request.model")
        try:
            result = operation()
            evaluation = evaluator(result)
            if not evaluation.get("passed"):
                failed = [key for key, passed in evaluation.get("checks", {}).items() if not passed]
                raise AtomClientError(f"{name} output failed deterministic validation: {', '.join(failed)}")
            elapsed_ms = round((time.monotonic() - operation_started) * 1000)
            spans.append(trace_span(trace_id, uuid.uuid4().hex[:16], root_span_id, f"atom.gpu.{name}", span_started, time.time_ns(), {
                **attributes, "atom.elapsed_ms": elapsed_ms, "atom.validation.status": "passed",
                "atom.validation.checks": json.dumps(evaluation.get("checks", {}), sort_keys=True),
                **artifact_trace_attributes(result),
            }))
            response_records.append(gpu_response_record(output_dir, run_number, name, prompt, result, "passed", elapsed_ms, model=requested_model, parameters={key: value for key, value in (extra or {}).items() if key != "gen_ai.request.model"}))
            _write_json(responses_path, response_archive)
            return {"capability": name, "status": "passed", "elapsed_ms": elapsed_ms, "checks": evaluation.get("checks", {}), "result": result}
        except Exception as error:
            elapsed_ms = round((time.monotonic() - operation_started) * 1000)
            spans.append(trace_span(trace_id, uuid.uuid4().hex[:16], root_span_id, f"atom.gpu.{name}", span_started, time.time_ns(), {
                **attributes, "atom.validation.status": "failed",
            }, error))
            response_records.append(gpu_response_record(output_dir, run_number, name, prompt, locals().get("result"), "failed", elapsed_ms, model=requested_model, parameters={key: value for key, value in (extra or {}).items() if key != "gen_ai.request.model"}, error=str(error)))
            _write_json(responses_path, response_archive)
            errors.append({"capability": name, "type": type(error).__name__, "message": str(error)})
            return {"capability": name, "status": "failed", "elapsed_ms": elapsed_ms, "error": str(error)}

    def text_evaluator(result: dict[str, Any]) -> dict[str, Any]:
        value = result.get("output", {}).get("text") if isinstance(result.get("output"), dict) else None
        return {"passed": isinstance(value, str) and bool(value.strip()), "checks": {"nonempty_text": isinstance(value, str) and bool(value.strip())}}

    def scene_evaluator(result: dict[str, Any]) -> dict[str, Any]:
        text = result.get("output", {}).get("text") if isinstance(result.get("output"), dict) else ""
        candidate = text.find("{") if isinstance(text, str) else -1
        parsed: dict[str, Any] = {}
        if candidate >= 0:
            try:
                parsed, _ = json.JSONDecoder().raw_decode(text[candidate:])
            except json.JSONDecodeError:
                pass
        scenes = parsed.get("scenes") if isinstance(parsed, dict) else None
        valid = isinstance(scenes, list) and len(scenes) == 3 and all(isinstance(item, dict) and all(isinstance(item.get(key), str) and item[key].strip() for key in ("beat", "visual", "narration")) for item in scenes)
        return {"passed": valid, "checks": {"three_structured_scenes": valid}}

    text_prompt = "Summarize this incident in three concise bullet points: the checkout service failed for 12 minutes, 8% of payments were declined, retries recovered most orders, and no customer data was lost. Include the duration, payment impact, recovery, and data status."
    code_prompt = "Return only Python code. Define square(number) for integers and floats. It must return number * number, include a type hint and a short docstring, and handle negative values correctly."
    scene_prompt = "Create exactly three concise video scenes using only these facts: vineyard soil sensors changed irrigation timing; water use fell 18% over six months; yield stayed the same. Return JSON only in this shape: {\"scenes\":[{\"beat\":\"...\",\"visual\":\"...\",\"narration\":\"...\"}]}. Do not invent facts."
    decision_state = "A customer says: I was charged twice for this order. Please refund the duplicate charge."
    decision_questions = {"refund": {"type": "noul", "instructions": "Is the customer asking for a refund?"}}
    extraction_document = "Invoice 1042 from Acme, total $85.00."
    extraction_template = {"invoice_number": "string", "vendor": "string", "total": "number"}
    image_specs = [(prompt, 43001 + index) for index, prompt in enumerate(GPU_TEST_IMAGE_PROMPTS)]
    image_metrics: list[int] = []
    text_metrics: list[int] = []
    token_rates: list[float] = []

    for run_number in range(1, runs + 1):
        if progress:
            progress(f"Run {run_number}/{runs}")
        run_dir = output_dir / f"run-{run_number}"
        run_dir.mkdir(parents=True, exist_ok=True)
        step_records: list[dict[str, Any]] = []

        def add(record: dict[str, Any]) -> bool:
            step_records.append({key: value for key, value in record.items() if key != "result"})
            if record["status"] == "passed":
                if record["capability"].startswith("image-"):
                    image_metrics.append(record["elapsed_ms"])
                else:
                    text_metrics.append(record["elapsed_ms"])
                result = record.get("result", {})
                usage = result.get("usage") if isinstance(result, dict) and isinstance(result.get("usage"), dict) else {}
                timings = usage.get("runtime_timings") if isinstance(usage.get("runtime_timings"), dict) else {}
                rate = timings.get("predicted_per_second")
                if isinstance(rate, (int, float)):
                    token_rates.append(float(rate))
                if progress:
                    progress(f"  {record['capability']:<21} passed  {format_elapsed_ms(record['elapsed_ms'])}")
                return True
            if progress:
                progress(f"  {record['capability']:<21} failed  {record.get('error', 'unknown error')}")
            return False

        text_record = measure(run_number, "text-generation", text_prompt, lambda: generate_text(client, text_prompt), lambda result: evaluate_test_output("text", result), {"gen_ai.request.model": DEFAULT_MODEL})
        if not add(text_record):
            results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break
        code_record = measure(run_number, "code-generation", code_prompt, lambda: generate_code(client, code_prompt), lambda result: evaluate_test_output("code", result), {"gen_ai.request.model": DEFAULT_MODEL})
        if not add(code_record):
            results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break
        scene_record = measure(run_number, "scene-composition", scene_prompt, lambda: generate_text(client, scene_prompt, max_tokens=1024, chat_template_kwargs={"enable_thinking": False}), scene_evaluator, {"gen_ai.request.model": DEFAULT_MODEL})
        if not add(scene_record):
            results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break
        decision_prompt = json.dumps({"state": decision_state, "questions": decision_questions}, ensure_ascii=False, sort_keys=True)
        decision_record = measure(run_number, "decision", decision_prompt, lambda: decide(client, decision_state, decision_questions), lambda result: evaluate_test_output("decision", result), {"gen_ai.request.model": "d1-3b"})
        if not add(decision_record):
            results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break
        extraction_prompt = json.dumps({"document": extraction_document, "template": extraction_template}, ensure_ascii=False, sort_keys=True)
        extraction_record = measure(run_number, "extraction", extraction_prompt, lambda: extract(client, extraction_document, extraction_template), lambda result: evaluate_test_output("extraction", result), {"gen_ai.request.model": "nuextract-2.0-2b"})
        if not add(extraction_record):
            results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break

        for image_index, (prompt, seed) in enumerate(image_specs, start=1):
            image_path = run_dir / f"image-{image_index:02d}.png"
            record = measure(run_number, f"image-{image_index:02d}", prompt, lambda prompt=prompt, image_path=image_path, seed=seed: generate_image(client, prompt, image_path, 512, 512, 8, seed), lambda result: evaluate_test_output("image", result), {
                "gen_ai.output.type": "image", "atom.image.width": 512, "atom.image.height": 512, "atom.sample.steps": 8, "atom.image.seed": seed,
            })
            if not add(record):
                results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break
        else:
            results.append({"id": f"run-{run_number}", "status": "passed", "steps": step_records})
            continue
        break

    system_after = client.require("GET", "/system")
    (output_dir / "system-after.json").write_text(json.dumps(system_after, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    spans.append(_snapshot_span(trace_id, root_span_id, time.time_ns(), time.time_ns(), "atom.gpu.snapshot.after", system_after))
    passed = bool(results) and not errors and all(item["status"] == "passed" for item in results) and len(results) == runs
    summary = {
        "text_generation": {"median_elapsed_ms": round(statistics.median(text_metrics)) if text_metrics else None, "samples": len(text_metrics)},
        "image_generation": {"median_elapsed_ms": round(statistics.median(image_metrics)) if image_metrics else None, "samples": len(image_metrics)},
        "output_tokens_per_second": {"median": round(statistics.median(token_rates), 2) if token_rates else None, "samples": len(token_rates)},
    }
    manifest = {
        "schema": "atom.test.gpu-manifest/v1", "result": "passed" if passed else "failed", "profile": "gpu",
        "server_version": version, "runs_requested": runs, "runs_completed": len(results),
        "hardware_before": {key: system_before.get(key) for key in ("gpu", "ram_mb", "software")},
        "hardware_after": {key: system_after.get(key) for key in ("gpu", "ram_mb", "software")},
        "startup": (system_after.get("bootstrap") or {}).get("elapsed_ms"),
        "summary": summary, "runs": results, "errors": errors,
        "responses": {"path": "responses.json", "records": len(response_records)},
        "quality_scope": "deterministic text and image-file checks; image aesthetics require human review",
        "workloads": {"text": text_prompt, "code": code_prompt, "scene_composition": scene_prompt, "decision": {"state": decision_state, "questions": decision_questions}, "extraction": {"document": extraction_document, "template": extraction_template}, "images": [{"prompt": prompt, "seed": seed, "width": 512, "height": 512, "steps": 8} for prompt, seed in image_specs]},
        "total_elapsed_ms": round((time.monotonic() - started) * 1000),
        "trace": {"format": "otlp-json", "path": "trace.json", "trace_id": trace_id},
    }
    ended_ns = time.time_ns()
    test_error = AtomClientError(errors[0]["message"]) if errors else None
    write_test_trace(output_dir, trace_id, root_span_id, started_ns, ended_ns, "gpu", client, spans, test_error)
    _write_json(output_dir / "manifest.json", manifest)
    (output_dir / "README.txt").write_text(
        "Atom GPU diagnostic output\n\n"
        "manifest.json is the summary and hardware comparison. responses.json contains full synthetic inputs and outputs in an easy-to-review form.\n"
        "trace.json is OTLP JSON with one span per request and before/after GPU snapshots.\n"
        "system-before.json and system-after.json contain node diagnostics. run-N/image-NN.png are the fixed-seed image artifacts.\n"
        "This test sends no video workload. A valid PNG is a technical check; review the images for visual quality.\n",
        encoding="utf-8",
    )
    return {"result": manifest["result"], "output_dir": str(output_dir), "manifest_file": str(output_dir / "manifest.json"), "trace_file": str(output_dir / "trace.json"), "trace_id": trace_id, "total_elapsed_ms": manifest["total_elapsed_ms"], "summary": summary, "runs": results, "errors": errors}


def gpu_test_summary(report: dict[str, Any]) -> str:
    result = "GPU resource check passed" if report.get("result") == "passed" else "GPU resource check failed"
    lines = [result, f"Elapsed: {format_elapsed_ms(report['total_elapsed_ms'])}"]
    for name, value in report.get("summary", {}).items():
        median = value.get("median_elapsed_ms")
        rate = value.get("median")
        if median is not None:
            lines.append(f"  {name.replace('_', ' ').title()}: median {format_elapsed_ms(median)} ({value['samples']} samples)")
        elif rate is not None:
            lines.append(f"  Output generation: median {rate} tokens/s ({value['samples']} samples)")
        else:
            lines.append(f"  {name.replace('_', ' ').title()}: unavailable")
    lines.extend([f"Output: {report['output_dir']}", f"Manifest: {report['manifest_file']}", f"OTLP trace: {report['trace_file']}", "No GPU video workload was sent."])
    return "\n".join(lines)
