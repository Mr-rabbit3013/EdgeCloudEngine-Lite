from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from MappingRobots.core.assertions import AssertionResult, evaluate_case
from MappingRobots.core.execution_ids import new_judgment_id
from MappingRobots.core.models import MirrorCase

logger = logging.getLogger(__name__)


@dataclass
class JudgmentRecord:
    judgment_id: str
    case_run_id: str
    case_ids: List[str]
    mode: str
    ok: bool
    outcome_expected: str
    outcome_actual: str
    message: str
    engine: str
    llm_raw: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "judgment_id": self.judgment_id,
            "case_run_id": self.case_run_id,
            "case_ids": self.case_ids,
            "mode": self.mode,
            "ok": self.ok,
            "outcome_expected": self.outcome_expected,
            "outcome_actual": self.outcome_actual,
            "message": self.message,
            "engine": self.engine,
            "llm_raw": self.llm_raw,
            "details": self.details,
        }


def load_judgment_settings(mirror_raw: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    mirror_raw = mirror_raw or {}
    j = mirror_raw.get("judgment") or {}
    mode = os.environ.get("MIRROR_JUDGE_MODE", str(j.get("mode", "rules"))).strip().lower()
    return {
        "mode": mode,
        "llm_enabled": mode in {"llm", "hybrid"},
        "llm_fallback_to_rules": bool(j.get("llm_fallback_to_rules", True)),
        "aggregator_base_url": os.environ.get("AGGREGATOR_BASE_URL", j.get("aggregator_base_url", "")).strip(),
        "aggregator_api_key": os.environ.get("AGGREGATOR_API_KEY", j.get("aggregator_api_key", "")).strip(),
        "aggregator_model": os.environ.get("AGGREGATOR_MODEL", j.get("model", "glm-5.1")).strip(),
    }


def judge_case_run(
    *,
    case: MirrorCase,
    case_run_id: str,
    case_ids: List[str],
    device_reports: Dict[str, Dict[str, Any]],
    rpa_exec_map: Optional[Dict[str, str]] = None,
    settings: Optional[Dict[str, Any]] = None,
) -> JudgmentRecord:
    """判定一次 case_run：默认规则引擎；mode=llm/hybrid 时调用大模型辅助。"""
    settings = settings or load_judgment_settings()
    mode = settings.get("mode", "rules")
    rules_result: AssertionResult = evaluate_case(case, device_reports)

    if mode == "rules":
        return _wrap_rules(rules_result, case_run_id=case_run_id, case_ids=case_ids, mode=mode)

    llm_result = _try_llm_judge(
        case=case,
        case_run_id=case_run_id,
        case_ids=case_ids,
        device_reports=device_reports,
        rules_result=rules_result,
        settings=settings,
        rpa_exec_map=rpa_exec_map,
    )
    if llm_result is not None:
        if mode == "hybrid":
            llm_result.ok = llm_result.ok and rules_result.ok
            llm_result.message = f"hybrid rules={rules_result.ok} llm={llm_result.ok}; {llm_result.message}"
            llm_result.details["rules"] = rules_result.to_dict()
        return llm_result

    if settings.get("llm_fallback_to_rules", True):
        rec = _wrap_rules(rules_result, case_run_id=case_run_id, case_ids=case_ids, mode=mode)
        rec.message = f"llm_unavailable fallback rules; {rec.message}"
        return rec
    return _wrap_rules(
        rules_result,
        case_run_id=case_run_id,
        case_ids=case_ids,
        mode=mode,
        ok=False,
        message="llm_unavailable and fallback disabled",
    )


def _wrap_rules(
    rules_result: AssertionResult,
    *,
    case_run_id: str,
    case_ids: List[str],
    mode: str,
    ok: Optional[bool] = None,
    message: Optional[str] = None,
) -> JudgmentRecord:
    return JudgmentRecord(
        judgment_id=new_judgment_id(case_run_id),
        case_run_id=case_run_id,
        case_ids=case_ids,
        mode=mode,
        ok=rules_result.ok if ok is None else ok,
        outcome_expected=rules_result.outcome_expected,
        outcome_actual=rules_result.outcome_actual,
        message=message or rules_result.message,
        engine="rules",
        details={"table_sync": rules_result.table_sync, "timeline": rules_result.timeline},
    )


def _try_llm_judge(
    *,
    case: MirrorCase,
    case_run_id: str,
    case_ids: List[str],
    device_reports: Dict[str, Dict[str, Any]],
    rules_result: AssertionResult,
    settings: Dict[str, Any],
    rpa_exec_map: Optional[Dict[str, str]],
) -> Optional[JudgmentRecord]:
    base_url = settings.get("aggregator_base_url") or ""
    api_key = settings.get("aggregator_api_key") or ""
    if not base_url or not api_key:
        logger.warning("[judgment] LLM 未配置 AGGREGATOR_BASE_URL / AGGREGATOR_API_KEY")
        return None

    prompt = _build_llm_prompt(case, device_reports, rules_result, rpa_exec_map or {})
    try:
        raw = _call_aggregator_chat(
            base_url=base_url,
            api_key=api_key,
            model=settings.get("aggregator_model", "glm-5.1"),
            prompt=prompt,
        )
        parsed = _parse_llm_verdict(raw)
        return JudgmentRecord(
            judgment_id=new_judgment_id(case_run_id),
            case_run_id=case_run_id,
            case_ids=case_ids,
            mode=settings.get("mode", "llm"),
            ok=bool(parsed.get("pass")),
            outcome_expected=case.expect.outcome,
            outcome_actual=str(parsed.get("outcome_actual", rules_result.outcome_actual)),
            message=str(parsed.get("reason", raw[:200])),
            engine="llm",
            llm_raw=raw,
            details={"rules_hint": rules_result.to_dict(), "llm_json": parsed},
        )
    except Exception as exc:
        logger.warning("[judgment] LLM 调用失败: %s", exc)
        return None


def _build_llm_prompt(
    case: MirrorCase,
    device_reports: Dict[str, Dict[str, Any]],
    rules_result: AssertionResult,
    rpa_exec_map: Dict[str, str],
) -> str:
    payload = {
        "case_id": case.case_id,
        "title": case.title,
        "expect_outcome": case.expect.outcome,
        "rules_engine": rules_result.to_dict(),
        "devices": {
            label: {
                "rpa_exec_id": rpa_exec_map.get(label, ""),
                "room_id": rep.get("room_id"),
                "steps": rep.get("steps"),
                "last_texts": (rep.get("last_texts") or [])[:30],
                "polls": (rep.get("polls") or [])[-5:],
            }
            for label, rep in device_reports.items()
        },
    }
    return (
        "你是镜像机器人自动化测试判定器。根据 OCR 轮询与规则引擎结果，判断本用例是否通过。\n"
        "只输出 JSON：{\"pass\": true/false, \"outcome_actual\": \"...\", \"reason\": \"...\"}\n"
        f"数据：\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def _call_aggregator_chat(*, base_url: str, api_key: str, model: str, prompt: str) -> str:
    import requests

    url = base_url.rstrip("/")
    if not url.endswith("/v1/chat/completions"):
        url = f"{url}/v1/chat/completions"
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
        },
        timeout=120,
    )
    resp.raise_for_status()
    data = resp.json()
    return str(data["choices"][0]["message"]["content"])


def _parse_llm_verdict(text: str) -> Dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1] if len(lines) > 2 else lines)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        lowered = text.lower()
        return {
            "pass": "pass" in lowered or "通过" in text,
            "outcome_actual": "unknown",
            "reason": text[:500],
        }
