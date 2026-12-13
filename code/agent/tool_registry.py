"""Tool definitions shown to the model, and the single execution path for its calls.

The agent sees ten tools (the eight read/scenario tools plus `submit_finding` and `finalize`). Schemas for the two
judgement tools come from the Pydantic action models so the contract cannot drift. Every failure is a typed
`ToolResponse`; nothing here raises into the loop.
"""
from __future__ import annotations

import copy
import json
from typing import Any, Union

from pydantic import BaseModel, ValidationError

from models.actions import Finalize, SubmitFinding
from models.tool_results import ErrorCode, ToolResponse, fail
from tools.toolbox import CaseToolbox

READ_TOOLS = ("get_candidate", "inspect_delivery_evidence", "get_comparison", "get_video_segments",
              "get_creative_facts", "get_peer_benchmark", "solve_scenario", "estimate_experiment")


def json_schema(model: type[BaseModel], drop: tuple[str, ...] = ("type",)) -> dict:
    """Pydantic model -> function-parameter schema with refs inlined (optional fields stay optional)."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, list):
            return [resolve(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return resolve(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
        return {k: resolve(v) for k, v in node.items() if k not in ("title", "default")}

    out = resolve(schema)
    for key in drop:
        out.get("properties", {}).pop(key, None)
        if key in out.get("required", []):
            out["required"].remove(key)
    return out


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required,
                       "additionalProperties": False}}}


_S = {"type": "string"}
_N = {"type": "number"}


def definitions() -> list[dict]:
    return [
        _fn("get_candidate", "The engine's full verdict for one (scope, ad) placement: disposition and reasons, pooled "
            "metrics with statuses, per-constraint results, limits and caps, canonical allocation.",
            {"scope_id": _S, "ad_id": _S}, ["scope_id", "ad_id"]),
        _fn("inspect_delivery_evidence", "Why a figure is pending, projected or superseded: the delivery, every visible "
            "outcome/secondary report version and the authoritative ones selected. Takes a DELIVERY id (listed per candidate in the overview), not a report id.", {"delivery_id": _S}, ["delivery_id"]),
        _fn("get_comparison", "A recorded A/B comparison: arm results, what varied, what was held fixed, assignment-"
            "validity flags. It never concludes causality itself.", {"comparison_id": _S}, ["comparison_id"]),
        _fn("get_video_segments", "Per-segment retention and CTA-per-100-starts for a video delivery. A hypothesis "
            "generator only; it cannot prove a creative change would work.", {"delivery_id": _S}, ["delivery_id"]),
        _fn("get_creative_facts", "Ad copy, CTA and the cached image/video-segment captions (visible content and "
            "on-screen text). Captions are lower-trust evidence.", {"ad_id": _S}, ["ad_id"]),
        _fn("get_peer_benchmark", "Benchmark-only peer records with comparability criteria. Peers are never fundable.",
            {"ad_id": _S}, []),
        _fn("solve_scenario", "Counterfactual re-solve excluding some placements (stress tests, what-would-change). "
            "The result can never be finalized.",
            {"exclude": {"type": "array", "items": {"type": "object", "properties": {"scope_id": _S, "ad_id": _S},
                                                    "required": ["scope_id", "ad_id"]}}, "note": _S}, ["exclude"]),
        _fn("estimate_experiment", "Test cost, budget fit and timeline arithmetic. Uses the test design stated in the "
            "requirements; override fields only to explore alternatives.",
            {"media_per_arm_usd": _N, "arms": {"type": "integer"}, "setup_fee_usd": _N, "other_fees_usd": _N,
             "delivery_days": {"type": "integer"}, "review_days": {"type": "integer"}, "start_date": _S,
             "deadline": _S, "required_per_arm": {"type": "integer"}}, []),
        {"type": "function", "function": {
            "name": "submit_finding",
            "description": "Remove an ad (optionally in one scope) from funding because a case text states a restriction. "
                           "`quote` must occur literally in the cited source; vision captions alone are never enough.",
            "parameters": json_schema(SubmitFinding)}},
        {"type": "function", "function": {
            "name": "finalize",
            "description": "End the case. Needs the canonical solver handle and a disposition for EVERY candidate. "
                           "Carries judgement text only; allocations and metrics are assembled from the canonical solve.",
            "parameters": json_schema(Finalize)}},
    ]


def _errors(exc: Exception) -> list[str]:
    if isinstance(exc, ValidationError):
        return [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()][:8]
    return [str(exc)]


class ToolRegistry:
    def __init__(self, toolbox: CaseToolbox):
        self.toolbox = toolbox
        self.tools = definitions()

    def execute(self, name: str, raw_arguments: str) -> ToolResponse:
        v = self.toolbox.pack.version
        try:
            args = json.loads(raw_arguments) if raw_arguments.strip() else {}
            if not isinstance(args, dict):
                raise ValueError("arguments must be a JSON object")
        except ValueError as exc:
            return fail(name, ErrorCode.INVALID_ARGUMENT, f"arguments are not a valid JSON object: {exc}", pack_version=v)
        if name == "submit_finding":
            return self._typed(name, SubmitFinding, args, self.toolbox.submit_finding)
        if name == "finalize":
            return self._typed(name, Finalize, args, self.toolbox.finalize)
        return self.toolbox.call(name, args)

    def parse_finalize(self, raw_arguments: str) -> Union[Finalize, ToolResponse]:
        try:
            return Finalize.model_validate({**json.loads(raw_arguments), "type": "finalize"})
        except (ValueError, ValidationError) as exc:
            return fail("finalize", ErrorCode.INVALID_ARGUMENT, "finalize arguments are invalid",
                        pack_version=self.toolbox.pack.version, errors=_errors(exc))

    def _typed(self, name, model, args, fn) -> ToolResponse:
        try:
            return fn(model.model_validate({**args, "type": name}))
        except ValidationError as exc:
            return fail(name, ErrorCode.INVALID_ARGUMENT, f"{name} arguments are invalid",
                        pack_version=self.toolbox.pack.version, errors=_errors(exc))
