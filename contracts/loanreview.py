# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }

"""LoanApplicationReview — loan application scoring by GenLayer consensus.

Anyone registers a loan application (applicant identity, income statement,
credit history, collateral description, loan purpose, repayment plan — each
as inline text evidence). Anyone triggers a review. The leader passes the
evidence to an LLM, which scores the application 0-100 across five criteria:
income stability, credit history, collateral strength, purpose clarity,
repayment capacity. The total is the deterministic sum of the five criteria
(0-500) and the verdict band is derived from the total: approve (>= 400),
conditional (300-399), reject (< 300). Every validator independently re-runs
the scoring on the same evidence; consensus accepts only when the validator
total is within +/-15 points AND the verdict band matches, so no single
leader can set a score alone. The owner can close an application. No money
moves in this contract — no GEN transfers, no payments, no lending.

Written for the GenLayer v0.6 SDK (py-genlayer:kzybg95x...): storage types and
the storage decorator come from genlayer.storage, the sender is
gl.message.sender_address, and consensus uses gl.vm.run_nondet.
"""

import json
from dataclasses import dataclass

import genlayer as gl
from genlayer import Address, u256
from genlayer.storage import DynArray, TreeMap, allow as allow_storage

ERROR_EXPECTED = "[EXPECTED]"
ERROR_EXTERNAL = "[EXTERNAL]"
ERROR_TRANSIENT = "[TRANSIENT]"
ERROR_LLM = "[LLM_ERROR]"

MAX_EVIDENCE_CHARS = 6000


@allow_storage
@dataclass
class Application:
    applicant_name: str
    income_statement: str
    credit_history: str
    collateral: str
    purpose: str
    repayment_plan: str
    status: str
    income_score: u256
    credit_score: u256
    collateral_score: u256
    purpose_score: u256
    repayment_score: u256
    total_score: u256
    verdict: str
    rationale: str


def _verdict_band(total: int) -> str:
    if total >= 400:
        return "approve"
    if total >= 300:
        return "conditional"
    return "reject"


def _clamp_score(value: int) -> int:
    if value < 0:
        return 0
    if value > 100:
        return 100
    return value


def _parse_score(analysis: dict, key: str) -> int:
    """Extract one 0-100 criterion score from an LLM response, defensively."""
    if not isinstance(analysis, dict):
        raise gl.vm.UserError(f"{ERROR_LLM} Non-dict LLM response: {type(analysis)}")
    raw = analysis.get(key)
    if raw is None:
        for alt in ("score", "rating", "points", "value", "result"):
            if alt in analysis:
                raw = analysis[alt]
                break
    if raw is None:
        raise gl.vm.UserError(f"{ERROR_LLM} Missing '{key}'. Keys: {list(analysis.keys())}")
    try:
        return _clamp_score(int(round(float(str(raw).strip()))))
    except (ValueError, TypeError):
        raise gl.vm.UserError(f"{ERROR_LLM} Non-numeric score for '{key}': {raw}")


def _parse_scores(analysis) -> dict:
    """Parse the five criterion scores plus rationale from an LLM response."""
    if isinstance(analysis, str):
        first = analysis.find("{")
        last = analysis.rfind("}")
        if first < 0 or last < 0 or last <= first:
            raise gl.vm.UserError(f"{ERROR_LLM} LLM returned no JSON object")
        text = analysis[first : last + 1]
        try:
            analysis = json.loads(text)
        except Exception as e:
            raise gl.vm.UserError(f"{ERROR_LLM} LLM JSON unparseable: {e}")
    if not isinstance(analysis, dict):
        raise gl.vm.UserError(f"{ERROR_LLM} Non-dict LLM response: {type(analysis)}")
    income = _parse_score(analysis, "income_stability")
    credit = _parse_score(analysis, "credit_history")
    collateral = _parse_score(analysis, "collateral_strength")
    purpose = _parse_score(analysis, "purpose_clarity")
    repayment = _parse_score(analysis, "repayment_capacity")
    rationale = analysis.get("rationale", "")
    if rationale is None:
        rationale = ""
    rationale = str(rationale)[:500]
    total = income + credit + collateral + purpose + repayment
    return {
        "income_stability": income,
        "credit_history": credit,
        "collateral_strength": collateral,
        "purpose_clarity": purpose,
        "repayment_capacity": repayment,
        "total_score": total,
        "verdict": _verdict_band(total),
        "rationale": rationale,
    }


def _result_message(res) -> str:
    """Message text of a leader Result (UserError carries .data, VMError .message)."""
    if hasattr(res, "data"):
        return str(res.data)
    if hasattr(res, "message"):
        return str(res.message)
    return str(res)


def _handle_leader_error(leaders_res, leader_fn) -> bool:
    leader_msg = _result_message(leaders_res)
    try:
        leader_fn()
        return False
    except gl.vm.UserError as e:
        validator_msg = str(e.data) if hasattr(e, "data") else str(e)
        if validator_msg.startswith(ERROR_EXPECTED) or validator_msg.startswith(ERROR_EXTERNAL):
            return validator_msg == leader_msg
        if validator_msg.startswith(ERROR_TRANSIENT) and leader_msg.startswith(ERROR_TRANSIENT):
            return True
        return False
    except Exception:
        return False


class LoanApplicationReview(gl.contract.Contract):
    owner: Address
    applications: TreeMap[str, Application]
    application_ids: DynArray[str]
    application_count: u256

    def __init__(self):
        self.owner = gl.message.sender_address
        self.application_count = u256(0)

    @gl.public.write
    def register_application(
        self,
        app_id: str,
        applicant_name: str,
        income_statement: str,
        credit_history: str,
        collateral: str,
        purpose: str,
        repayment_plan: str,
    ) -> str:
        if app_id is None or app_id.strip() == "":
            raise gl.vm.UserError(f"{ERROR_EXPECTED} app_id must not be empty")
        if applicant_name is None or applicant_name.strip() == "":
            raise gl.vm.UserError(f"{ERROR_EXPECTED} applicant_name must not be empty")
        if app_id in self.applications:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Application already exists: {app_id}")
        has_evidence = (
            income_statement.strip() != ""
            or credit_history.strip() != ""
            or collateral.strip() != ""
            or purpose.strip() != ""
            or repayment_plan.strip() != ""
        )
        if not has_evidence:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} At least one evidence field is required")
        app = Application(
            applicant_name=applicant_name,
            income_statement=income_statement,
            credit_history=credit_history,
            collateral=collateral,
            purpose=purpose,
            repayment_plan=repayment_plan,
            status="pending",
            income_score=u256(0),
            credit_score=u256(0),
            collateral_score=u256(0),
            purpose_score=u256(0),
            repayment_score=u256(0),
            total_score=u256(0),
            verdict="unreviewed",
            rationale="",
        )
        self.applications[app_id] = app
        self.application_ids.append(app_id)
        self.application_count = self.application_count + u256(1)
        return app_id

    @gl.public.write
    def review_application(self, app_id: str) -> dict:
        if app_id not in self.applications:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Unknown application: {app_id}")
        app = self.applications[app_id]
        if app.status == "closed":
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Application is closed: {app_id}")
        # Copy plain values out of storage: the nondet closures must only
        # capture plain data, never a storage-backed object.
        applicant_name = app.applicant_name
        income_statement = app.income_statement
        credit_history = app.credit_history
        collateral = app.collateral
        purpose = app.purpose
        repayment_plan = app.repayment_plan

        def leader_fn():
            evidence_parts = []
            if income_statement.strip() != "":
                evidence_parts.append("INCOME STATEMENT:\n" + income_statement[:MAX_EVIDENCE_CHARS])
            if credit_history.strip() != "":
                evidence_parts.append("CREDIT HISTORY:\n" + credit_history[:MAX_EVIDENCE_CHARS])
            if collateral.strip() != "":
                evidence_parts.append("COLLATERAL:\n" + collateral[:MAX_EVIDENCE_CHARS])
            if purpose.strip() != "":
                evidence_parts.append("LOAN PURPOSE:\n" + purpose[:MAX_EVIDENCE_CHARS])
            if repayment_plan.strip() != "":
                evidence_parts.append("REPAYMENT PLAN:\n" + repayment_plan[:MAX_EVIDENCE_CHARS])
            if len(evidence_parts) == 0:
                raise gl.vm.UserError(f"{ERROR_EXPECTED} No evidence could be retrieved for {app_id}")
            evidence = "\n\n".join(evidence_parts)
            prompt = (
                "Loan application review. Score this loan application "
                "0-100 on each of five criteria, judging only the evidence below. "
                "Be strict and evidence-based: give a high score only when the evidence "
                "clearly supports it, a low score when evidence is thin or missing.\n"
                "Criteria: income_stability (steady, verifiable income and employment), "
                "credit_history (past borrowing, repayment record, defaults), "
                "collateral_strength (value, liquidity and enforceability of collateral), "
                "purpose_clarity (clear, lawful, productive use of the loan), "
                "repayment_capacity (income vs instalments, realistic repayment plan).\n"
                "Return ONLY strict JSON with integer scores and a short rationale: "
                '{"income_stability": 0, "credit_history": 0, "collateral_strength": 0, '
                '"purpose_clarity": 0, "repayment_capacity": 0, "rationale": "..."}.\n\n'
                f"APPLICANT: {applicant_name}\n\n"
                f"EVIDENCE:\n{evidence}"
            )
            analysis = gl.nondet.exec_prompt(prompt, response_format="text")
            # NOTE: response_format="text" (not "json") on purpose. The v0.6
            # SDK decodes a "json" response by json.loads-ing text, while the
            # direct-test mocks auto-parse JSON strings into dicts, so the two
            # disagree; _parse_scores defensively handles both str and dict,
            # and works identically against the live LLM either way.
            return _parse_scores(analysis)

        def validator_fn(leaders_res: gl.vm.Result) -> bool:
            if not isinstance(leaders_res, gl.vm.Return):
                return _handle_leader_error(leaders_res, leader_fn)
            validator_result = leader_fn()
            leader_total = leaders_res.calldata["total_score"]
            validator_total = validator_result["total_score"]
            if leader_total > validator_total + 15 or leader_total < validator_total - 15:
                return False
            if leaders_res.calldata["verdict"] != validator_result["verdict"]:
                return False
            return True

        result = gl.vm.run_nondet(leader_fn, validator_fn)
        app = self.applications[app_id]
        app.income_score = u256(result["income_stability"])
        app.credit_score = u256(result["credit_history"])
        app.collateral_score = u256(result["collateral_strength"])
        app.purpose_score = u256(result["purpose_clarity"])
        app.repayment_score = u256(result["repayment_capacity"])
        app.total_score = u256(result["total_score"])
        app.verdict = result["verdict"]
        app.rationale = result["rationale"]
        app.status = "reviewed"
        self.applications[app_id] = app
        return result

    @gl.public.write
    def close_application(self, app_id: str) -> None:
        if gl.message.sender_address != self.owner:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Only owner can close applications")
        if app_id not in self.applications:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Unknown application: {app_id}")
        app = self.applications[app_id]
        if app.status == "closed":
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Application already closed: {app_id}")
        app.status = "closed"
        self.applications[app_id] = app

    @gl.public.view
    def get_application(self, app_id: str) -> dict:
        if app_id not in self.applications:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Unknown application: {app_id}")
        app = self.applications[app_id]
        return {
            "app_id": app_id,
            "applicant_name": app.applicant_name,
            "status": app.status,
            "income_score": int(app.income_score),
            "credit_score": int(app.credit_score),
            "collateral_score": int(app.collateral_score),
            "purpose_score": int(app.purpose_score),
            "repayment_score": int(app.repayment_score),
            "total_score": int(app.total_score),
            "verdict": app.verdict,
            "rationale": app.rationale,
        }

    @gl.public.view
    def get_application_count(self) -> u256:
        return self.application_count

    @gl.public.view
    def get_application_ids(self) -> DynArray[str]:
        return self.application_ids
