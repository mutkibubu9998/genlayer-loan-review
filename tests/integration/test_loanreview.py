"""Integration tests for LoanApplicationReview against GLSim (localnet).

Full consensus: leader + validators run the real scoring flow.
"""

import json

from gltest import get_contract_factory
from gltest.assertions import tx_execution_succeeded

# GLSim has no real LLM key in this environment (no OPENAI/ANTHROPIC key), so
# the consensus review test drives the LLM through GLSim's per-transaction
# mock (validators[0].plugin_config.mock_response.response). The response is
# prose-wrapped JSON, as in the direct tests: GLSim's mock auto-parses a bare
# JSON string into a dict, which the v0.6 text decoder rejects.
MOCK_REVIEW_TEXT = "Review complete.\n" + json.dumps(
    {
        "income_stability": 88,
        "credit_history": 82,
        "collateral_strength": 76,
        "purpose_clarity": 90,
        "repayment_capacity": 84,
        "rationale": "Stable salaried income, clean repayment record, solid collateral, clear purpose.",
    }
) + "\nEnd of review."

MOCK_LLM_CONTEXT = {
    "validators": [
        {
            "provider": "glsim",
            "model": "direct",
            "config": {},
            "plugin": "glsim",
            "plugin_config": {
                "mock_response": {
                    "response": {
                        ".*Loan application review.*": MOCK_REVIEW_TEXT,
                    }
                }
            },
        }
    ]
}

APP_ID = "loan-int-001"
APP_ARGS = [
    APP_ID,
    "Rahim Uddin",
    "Salaried bank officer, monthly income BDT 85,000, employed 7 years at the same bank.",
    "Two prior loans, both repaid on time; no defaults; credit bureau score good.",
    "Apartment in Dhaka valued at BDT 8,500,000, clear title, registered mortgage offered.",
    "Working capital to expand a family grocery shop; shop trading 5 years, growing turnover.",
    "Monthly instalment BDT 18,000 against BDT 85,000 income; 36-month term; shop profits as backup.",
]


def test_register_and_count():
    factory = get_contract_factory("LoanApplicationReview")
    contract = factory.deploy(args=[])

    receipt = contract.register_application(args=APP_ARGS).transact()
    assert tx_execution_succeeded(receipt)

    count = contract.get_application_count(args=[]).call()
    assert int(count) == 1

    app = contract.get_application(args=[APP_ID]).call()
    assert app["applicant_name"] == "Rahim Uddin"
    assert app["status"] == "pending"
    assert int(app["total_score"]) == 0


def test_review_reaches_consensus():
    factory = get_contract_factory("LoanApplicationReview")
    contract = factory.deploy(args=[])

    receipt = contract.register_application(args=APP_ARGS).transact()
    assert tx_execution_succeeded(receipt)

    receipt = contract.review_application(args=[APP_ID]).transact(
        transaction_context=MOCK_LLM_CONTEXT
    )
    assert tx_execution_succeeded(receipt)

    app = contract.get_application(args=[APP_ID]).call()
    assert app["status"] == "reviewed"
    total = int(app["total_score"])
    assert total == 420
    assert app["verdict"] == "approve"
    assert int(app["income_score"]) <= 100
    assert int(app["credit_score"]) <= 100
    assert int(app["collateral_score"]) <= 100
    assert int(app["purpose_score"]) <= 100
    assert int(app["repayment_score"]) <= 100


def test_duplicate_register_fails():
    factory = get_contract_factory("LoanApplicationReview")
    contract = factory.deploy(args=[])

    receipt = contract.register_application(args=APP_ARGS).transact()
    assert tx_execution_succeeded(receipt)

    receipt = contract.register_application(args=APP_ARGS).transact()
    assert not tx_execution_succeeded(receipt)


def test_close_application_flow():
    factory = get_contract_factory("LoanApplicationReview")
    contract = factory.deploy(args=[])

    receipt = contract.register_application(args=APP_ARGS).transact()
    assert tx_execution_succeeded(receipt)

    receipt = contract.close_application(args=[APP_ID]).transact()
    assert tx_execution_succeeded(receipt)

    app = contract.get_application(args=[APP_ID]).call()
    assert app["status"] == "closed"

    receipt = contract.review_application(args=[APP_ID]).transact()
    assert not tx_execution_succeeded(receipt)
