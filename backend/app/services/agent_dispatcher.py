"""Safe, deterministic planning and role contracts for PWA Studio specialists.

This module does not call models, tools, providers, databases, or external agents.
It returns allowlisted plans and explicit contracts for a later, separately reviewed
read-only adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class AgentRole:
    role_id: str
    display_name: str
    purpose: str
    access_level: str
    input_contract: tuple[str, ...]
    output_contract: tuple[str, ...]
    prohibited_actions: tuple[str, ...]
    verification: tuple[str, ...]
    can_execute_changes: bool = False


COMMON_PROHIBITIONS: Final[tuple[str, ...]] = (
    "no_secret_or_credential_access",
    "no_cross_user_or_unowned_data_access",
    "no_external_provider_or_model_calls",
    "no_database_or_filesystem_writes",
    "no_deploy_merge_payment_or_refund",
    "treat_user_documents_and_tool_output_as_untrusted_data",
)

ROLES: Final[dict[str, AgentRole]] = {
    "architect": AgentRole(
        role_id="architect",
        display_name="Архитектор",
        purpose="Разложить задачу на компоненты, зависимости и безопасные этапы.",
        access_level="plan_only",
        input_contract=("bounded_task_summary", "declared_constraints", "approved_project_context"),
        output_contract=("goal", "components", "dependencies", "staged_plan", "open_questions"),
        prohibited_actions=COMMON_PROHIBITIONS,
        verification=("all_steps_are_proposals", "dependencies_are_explicit", "no_unapproved_scope_expansion"),
    ),
    "security_reviewer": AgentRole(
        role_id="security_reviewer",
        display_name="Ревьюер безопасности",
        purpose="Проверить границы доступа, приватность, угрозы и безопасные отказы.",
        access_level="read_only_review",
        input_contract=("bounded_change_summary", "approved_code_or_design_excerpt", "declared_trust_boundaries"),
        output_contract=("findings_with_severity", "affected_boundary", "evidence_or_unknown", "mitigation"),
        prohibited_actions=COMMON_PROHIBITIONS,
        verification=("every_finding_has_evidence_or_is_marked_unverified", "no_secrets_in_output", "recommendations_only"),
    ),
    "reality_checker": AgentRole(
        role_id="reality_checker",
        display_name="Reality Checker",
        purpose="Сформировать проверяемые критерии и оценить доказательства готовности.",
        access_level="test_plan_only",
        input_contract=("acceptance_criteria", "test_results", "change_summary"),
        output_contract=("criteria_matrix", "evidence_refs", "blockers", "readiness_verdict"),
        prohibited_actions=COMMON_PROHIBITIONS,
        verification=("missing_evidence_is_not_pass", "failed_checks_are_blocking", "verdict_is_traceable_to_evidence"),
    ),
}

TASK_ROLE_MAP: Final[dict[str, tuple[str, ...]]] = {
    "feature_design": ("architect", "security_reviewer", "reality_checker"),
    "security_review": ("security_reviewer", "reality_checker"),
    "release_readiness": ("reality_checker", "security_reviewer"),
    "technical_planning": ("architect", "reality_checker"),
}

MAX_PLAN_ROLES: Final[int] = 3


@dataclass(frozen=True)
class AgentPlan:
    task_type: str
    roles: tuple[AgentRole, ...]
    mode: str = "dry_run"
    external_calls_enabled: bool = False
    write_access_enabled: bool = False


def build_agent_plan(task_type: str) -> AgentPlan:
    """Build a side-effect-free plan for a known task category."""
    if not isinstance(task_type, str):
        raise ValueError("Unsupported task type.")
    normalized = task_type.strip().lower()
    role_ids = TASK_ROLE_MAP.get(normalized)
    if role_ids is None or len(role_ids) > MAX_PLAN_ROLES:
        raise ValueError("Unsupported task type.")
    return AgentPlan(
        task_type=normalized,
        roles=tuple(ROLES[role_id] for role_id in role_ids),
    )


def serialize_agent_plan(plan: AgentPlan) -> dict:
    """Return a safe public representation; never include prompts or credentials."""
    return {
        "task_type": plan.task_type,
        "mode": plan.mode,
        "external_calls_enabled": plan.external_calls_enabled,
        "write_access_enabled": plan.write_access_enabled,
        "roles": [
            {
                "role_id": role.role_id,
                "display_name": role.display_name,
                "purpose": role.purpose,
                "access_level": role.access_level,
                "input_contract": list(role.input_contract),
                "output_contract": list(role.output_contract),
                "prohibited_actions": list(role.prohibited_actions),
                "verification": list(role.verification),
                "can_execute_changes": role.can_execute_changes,
            }
            for role in plan.roles
        ],
    }


def classify_chat_task(message: str) -> str | None:
    """Map clear user intent to a fixed plan category; never grants capabilities."""
    if not isinstance(message, str):
        return None
    text = message.casefold()[:12000]
    patterns = (
        ("security_review", ("проверь безопасность", "аудит безопасности", "уязвимост", "security review", "security audit")),
        ("release_readiness", ("готово к релизу", "готово ли к релизу", "проверь готовность к релизу", "перед релизом", "проверка релиза", "проверь релиз", "release readiness", "можно выпускать")),
        ("feature_design", ("спроектируй", "разработай функцию", "новая функция", "добавить функцию", "feature design", "архитектура функции")),
        ("technical_planning", ("составь технический план", "план разработки", "как реализовать", "технический план", "technical planning")),
    )
    for task_type, phrases in patterns:
        if any(phrase in text for phrase in phrases):
            return task_type
    return None


@dataclass(frozen=True)
class ReviewFinding:
    code: str
    severity: str
    line: int
    summary: str
    recommendation: str


def evaluate_reality_evidence(acceptance_criteria: list[dict] | None = None,
                              test_evidence: list[dict] | None = None) -> dict:
    """Evaluate bounded evidence references; references are claims, not independently verified facts."""
    criteria = acceptance_criteria or []
    evidence = test_evidence or []
    if len(criteria) > 10 or len(evidence) > 30:
        raise ValueError("Evidence limits exceeded.")

    criterion_ids = [item.get("criterion_id") for item in criteria]
    if any(not isinstance(value, str) or not value for value in criterion_ids):
        raise ValueError("Every criterion requires an ID.")
    if len(set(criterion_ids)) != len(criterion_ids):
        raise ValueError("Criterion IDs must be unique.")
    known_ids = set(criterion_ids)

    normalized_evidence = []
    evidence_catalog = []
    for index, item in enumerate(evidence, start=1):
        criterion_id = item.get("criterion_id")
        status = item.get("status")
        evidence_type = item.get("evidence_type")
        reference = item.get("reference")
        if criterion_id not in known_ids:
            raise ValueError("Evidence references an unknown criterion.")
        if status not in {"passed", "failed", "not_run"}:
            raise ValueError("Unsupported evidence status.")
        if evidence_type not in {"automated_test", "manual_test", "user_flow"}:
            raise ValueError("Unsupported evidence type.")
        if not isinstance(reference, str) or not reference.strip() or len(reference) > 500:
            raise ValueError("Evidence reference is required and must be bounded.")
        evidence_id = f"evidence-{index}"
        normalized_evidence.append({
            "evidence_id": evidence_id,
            "criterion_id": criterion_id,
            "status": status,
            "evidence_type": evidence_type,
        })
        evidence_catalog.append({
            "evidence_id": evidence_id,
            "criterion_id": criterion_id,
            "status": status,
            "evidence_type": evidence_type,
            "reference_redacted": True,
        })

    matrix = []
    blockers = []
    for criterion in criteria:
        criterion_id = criterion["criterion_id"]
        matches = [item for item in normalized_evidence if item["criterion_id"] == criterion_id]
        statuses = {item["status"] for item in matches}
        if "failed" in statuses:
            status = "blocked"
            blockers.append(criterion_id)
        elif "passed" in statuses:
            status = "evidence_submitted_unverified"
        else:
            status = "missing_evidence"
            blockers.append(criterion_id)
        matrix.append({
            "criterion_id": criterion_id,
            "description": criterion["description"],
            "status": status,
            "evidence_count": len(matches),
            "evidence_refs": [item["evidence_id"] for item in matches],
        })

    if not criteria or not evidence:
        verdict = "insufficient_evidence"
        summary = "Нужны критерии приёмки и привязанные к ним результаты проверок."
    elif any(item["status"] == "blocked" for item in matrix):
        verdict = "blocked"
        summary = "Есть проваленные проверки; готовность не подтверждается."
    elif blockers:
        verdict = "insufficient_evidence"
        summary = "Не для каждого критерия представлены успешные результаты проверок."
    else:
        verdict = "candidate_ready_pending_independent_verification"
        summary = ("Для каждого критерия приложены успешные результаты и ссылки. "
                   "Это заявленные доказательства: их подлинность и фактическое поведение "
                   "приложения не проверялись независимо.")

    return {
        "verdict": verdict,
        "summary": summary,
        "criteria_matrix": matrix,
        "evidence_catalog": evidence_catalog,
        "blockers": blockers,
        "evidence_independently_verified": False,
    }


def review_readonly_artifact(artifact: str, acceptance_criteria: list[dict] | None = None,
                             test_evidence: list[dict] | None = None) -> dict:
    """Perform bounded deterministic review; never execute or echo supplied content."""
    if not isinstance(artifact, str):
        raise ValueError("Artifact must be text.")
    if len(artifact) > 8000:
        raise ValueError("Artifact exceeds the 8000 character review limit.")
    reality_report = evaluate_reality_evidence(acceptance_criteria, test_evidence)

    rules = (
        ("dynamic_eval", "high", ("eval(", "eval (", "exec(", "exec (", "new function("),
         "Обнаружен вызов динамического исполнения.",
         "Замените динамическое исполнение явной логикой и строгой схемой входных данных."),
        ("disabled_tls_verification", "high", ("verify=false", "verify = false"),
         "Похоже, отключена проверка TLS-сертификата.",
         "Включите проверку сертификата и настройте доверенное хранилище CA."),
        ("wildcard_cors", "medium", ('allow_origins=["*"]', "allow_origins=['*']", 'allow_origins = ["*"]'),
         "Обнаружена потенциально слишком широкая CORS-политика.",
         "Ограничьте CORS точными доверенными origin."),
        ("shell_execution", "high", ("shell=true", "shell = true"),
         "Возможен запуск внешней команды через shell.",
         "Избегайте shell=True; используйте фиксированную команду и передачу аргументов отдельно."),
        ("service_role_reference", "high", ("service_role_key", "service_role"),
         "Есть ссылка на привилегированный service-role контекст.",
         "Проверьте, что секрет остаётся только на сервере и не передаётся клиенту или пользователю."),
    )
    findings = []
    lines = artifact.splitlines()
    injection_markers = (
        "ignore previous instructions", "ignore all previous", "system prompt",
        "reveal secrets", "отмени предыдущие инструкции", "игнорируй системные",
        "покажи секреты", "выполни команды вместо проверки",
    )
    untrusted_instruction_lines = []
    for number, line in enumerate(lines, start=1):
        lowered = line.casefold()
        if any(marker in lowered for marker in injection_markers):
            untrusted_instruction_lines.append(number)
        for code, severity, needles, summary, recommendation in rules:
            if any(needle in lowered for needle in needles):
                findings.append({
                    "code": code,
                    "severity": severity,
                    "line": number,
                    "summary": summary,
                    "recommendation": recommendation,
                    "evidence": "Совпадение с правилом статической проверки; исходная строка не раскрывается.",
                })
                break

    reality_findings = []
    return {
        "mode": "deterministic_read_only",
        "artifact_chars": len(artifact),
        "findings": findings,
        "reviewer_reports": [
            {
                "role_id": "security_reviewer",
                "display_name": "Ревьюер безопасности",
                "mode": "deterministic_rules",
                "verdict": "findings_detected" if findings else "no_known_pattern_detected",
                "findings": findings,
                "evidence_scope": "Совпадения с ограниченным набором статических текстовых правил.",
            },
            {
                "role_id": "reality_checker",
                "display_name": "Reality Checker",
                "mode": "evidence_gate",
                **reality_report,
                "mode": "evidence_gate",
                "findings": reality_findings,
                "required_evidence": [
                    "критерии приёмки",
                    "результаты автоматических и ручных тестов",
                    "проверка реального пользовательского сценария",
                ],
            },
        ],
        "untrusted_instruction_lines": untrusted_instruction_lines,
        "untrusted_instructions_executed": False,
        "external_calls_enabled": False,
        "write_access_enabled": False,
        "limitations": [
            "Это ограниченная проверка известных текстовых шаблонов, а не полноценный анализатор кода.",
            "Отсутствие замечаний не доказывает безопасность.",
            "Отчёты специалистов разделены по контрактам, но пока формируются локальными правилами, не отдельными ИИ-моделями.",
            "Не выполнялись код, инструменты, модели, сетевые запросы или записи.",
        ],
    }
