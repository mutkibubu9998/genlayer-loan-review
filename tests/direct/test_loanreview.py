import json

import pytest

MOCK_SCORES = {
    "income_stability": 88,
    "credit_history": 82,
    "collateral_strength": 76,
    "purpose_clarity": 90,
    "repayment_capacity": 84,
    "rationale": "Stable salaried income, clean repayment record, solid collateral, clear purpose.",
}


def _register(contract, app_id="loan-001", name="Rahim Uddin"):
    return contract.register_application(
        app_id,
        name,
        "Salaried bank officer, monthly income BDT 85,000, employed 7 years at the same bank.",
        "Two prior loans, both repaid on time; no defaults; credit bureau score good.",
        "Apartment in Dhaka valued at BDT 8,500,000, clear title, registered mortgage offered.",
        "Working capital to expand a family grocery shop; shop trading 5 years, growing turnover.",
        "Monthly instalment BDT 18,000 against BDT 85,000 income; 36-month term; shop profits as backup.",
    )


def _mock_sources(direct_vm):
    direct_vm.mock_llm(
        r".*Loan application review.*",
        # Deliberately wrapped in prose: direct-mode mocks auto-parse a bare
        # JSON string into a dict, which the v0.6 text decoder rejects; the
        # contract's defensive parser extracts the {...} block either way.
        "Review complete.\n" + json.dumps(MOCK_SCORES) + "\nEnd of review.",
    )


def test_register_and_get(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy("contracts/loanreview.py")
    direct_vm.sender = direct_alice

    _register(contract)
    assert contract.get_application_count() == 1
    app = contract.get_application("loan-001")
    assert app["applicant_name"] == "Rahim Uddin"
    assert app["status"] == "pending"
    assert app["total_score"] == 0
    assert app["verdict"] == "unreviewed"
    assert contract.get_application_ids() == ["loan-001"] or list(contract.get_application_ids()) == ["loan-001"]


def test_register_duplicate_reverts(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy("contracts/loanreview.py")
    direct_vm.sender = direct_alice

    _register(contract)
    with direct_vm.expect_revert("already exists"):
        _register(contract)


def test_register_empty_app_id_reverts(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy("contracts/loanreview.py")
    direct_vm.sender = direct_alice

    with direct_vm.expect_revert("must not be empty"):
        contract.register_application(
            "", "Name", "Income.", "Credit.", "Collateral.", "Purpose.", "Plan.",
        )


def test_register_no_evidence_reverts(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy("contracts/loanreview.py")
    direct_vm.sender = direct_alice

    with direct_vm.expect_revert("evidence field"):
        contract.register_application(
            "loan-no-ev", "Name", "", "", "", "", "",
        )


def test_review_with_mocked_llm(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy("contracts/loanreview.py")
    direct_vm.sender = direct_alice
    _mock_sources(direct_vm)

    _register(contract)
    result = contract.review_application("loan-001")

    assert result["income_stability"] == 88
    assert result["credit_history"] == 82
    assert result["collateral_strength"] == 76
    assert result["purpose_clarity"] == 90
    assert result["repayment_capacity"] == 84
    assert result["total_score"] == 420
    assert result["verdict"] == "approve"

    app = contract.get_application("loan-001")
    assert app["status"] == "reviewed"
    assert app["total_score"] == 420
    assert app["verdict"] == "approve"
    assert app["income_score"] == 88
    assert "Stable salaried income" in app["rationale"]


def test_review_unknown_reverts(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy("contracts/loanreview.py")
    direct_vm.sender = direct_alice

    with direct_vm.expect_revert("Unknown application"):
        contract.review_application("loan-missing")


def test_close_application_owner_only(direct_vm, direct_deploy, direct_alice, direct_bob):
    direct_vm.sender = direct_alice
    contract = direct_deploy("contracts/loanreview.py")
    _register(contract)

    direct_vm.sender = direct_bob
    with direct_vm.expect_revert("Only owner"):
        contract.close_application("loan-001")

    direct_vm.sender = direct_alice
    contract.close_application("loan-001")
    assert contract.get_application("loan-001")["status"] == "closed"

    with direct_vm.expect_revert("already closed"):
        contract.close_application("loan-001")

    with direct_vm.expect_revert("is closed"):
        contract.review_application("loan-001")
