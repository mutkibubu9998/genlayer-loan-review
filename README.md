# LoanApplicationReview — GenLayer Intelligent Contract

Loan application scoring by GenLayer consensus. Anyone registers a loan
application (applicant identity, income statement, credit history,
collateral description, loan purpose, repayment plan — each as inline text
evidence). Anyone triggers a review. The leader passes the evidence to an
LLM, which scores the application 0–100 across five criteria — income
stability, credit history, collateral strength, purpose clarity, repayment
capacity. The total is the deterministic sum of the five criteria (0–500)
and the verdict band is derived from the total (`approve` ≥ 400,
`conditional` ≥ 300, otherwise `reject`). Every validator independently
re-runs the scoring on the same evidence; consensus accepts only when the
validator total is within ±15 points **and** the verdict band matches, so
no single leader can set a score alone. The owner can close an application.
No money moves in this contract — no GEN transfers, no payments, no lending.

## Deployed on StudioNet

- **Contract address:** `0x52783164C1601af5fE4499853F13Ed14b2A5ABf2`
- **Deploy tx hash:** `0x49052e7734c314e1ea4e6e060f3b21cd2b95c6ca4f0a0e9c26e7f2c17f9fd656`
- **Consensus:** ACCEPTED
- **Deployer:** `genlayer-builder` (`0x964a26eae6b98b0b14de7e42175110f50d6e5559`)
- **Deployed:** 2026-12-04 (GenLayer StudioNet, runner
  `py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0`)

## Live consensus proof (2026-12-04)

Application `app-live-001` (Rahim Uddin — salaried bank officer, BDT
85,000/month, 7 years employed; two prior loans repaid on time; Dhaka
apartment collateral valued at BDT 8,500,000; loan to expand a family
grocery shop; BDT 18,000/month instalment on a 36-month term) was
registered and reviewed on-chain:

- Register tx
  (`0xce3e51f9c29b2ce7480b38f1cdbfa41a8fdefad9a25b569de144ead9cccc9cbf`)
  — consensus ACCEPTED.
- Review tx
  (`0x928c28a5ef7fb33d2a1b82e81b0ce482cd3ab8366dcece8915bd084adf7139da`)
  reached consensus on the first attempt: **income 90, credit 85,
  collateral 90, purpose 88, repayment 84 — total 437, verdict
  `approve`**, stored on-chain with the leader's rationale.

## How it works

- `register_application(...)` — register an application with 7 string
  fields (app id, applicant name, income statement, credit history,
  collateral, purpose, repayment plan). At least one evidence field is
  required; duplicate ids revert.
- `review_application(app_id)` — leader prompts the LLM for strict JSON
  scores; a custom validator re-runs the scoring and accepts only on
  total ±15 and matching verdict band. Errors are classified
  `[EXPECTED]` / `[EXTERNAL]` / `[TRANSIENT]` / `[LLM_ERROR]` for consensus
  on failure paths.
- `close_application(app_id)` — owner only.
- `get_application(app_id)`, `get_application_count()`,
  `get_application_ids()` — read-only views.

## Tests

- Lint: `genvm-lint check contracts/loanreview.py` — AST 3/3 clean.
  (genvm-lint 0.11.0 cannot validate v0.6 runners — it looks for a `.tar`
  bundle while v0.6 runners ship as `.zip` — so the `validate` step reports
  `E101 Failed to load SDK`; AST lint + the tests below are the effective
  validation.)
- Direct mode: 7 tests, all passing — `pytest tests/direct/`
- GLSim integration (localnet, full consensus): 4 tests, all passing —
  `gltest tests/integration/ -v -s --network localnet` (start GLSim first:
  `.venv/bin/glsim --port 4000 --validators 5`)

Known tooling notes (v0.6, December 2026):

- The v0.6 SDK renamed several APIs vs the older skill docs:
  `gl.contract.Contract` (not `gl.Contract`), `gl.message.sender_address`
  (not `sender_account`), `gl.vm.run_nondet` (not `run_nondet_unsafe`),
  storage types + decorator from `genlayer.storage`
  (`TreeMap`, `DynArray`, `allow`, aliased here as `allow_storage`), and
  `gl.vm.UserError` carries its message in `.data`, not `.message`.
- The contract uses `response_format="text"` with a defensive JSON parser:
  in direct mode, `mock_llm` auto-parses a bare JSON string into a dict,
  which the v0.6 SDK's JSON decoder rejects; text + defensive parsing works
  identically against the live LLM.
- glsim (genlayer-test ≤ 0.30.2) has a calldata bug: it looks for the method
  name under the `"method"` key, but the v0.6 protocol puts it under the `""`
  key. The local venv's glsim is patched (`cd.get("method") or cd.get("")`)
  so integration tests pass; the contract itself is unaffected and deploys
  fine on StudioNet.
- StudioNet is fee-charging since v0.6: deploy/write with a full fee
  distribution from `genlayer estimate-fees` (a bare
  `executionBudgetPerRound` alone leaves the fee value at zero and the tx
  reverts with `FeeValueMustBeNonZero`). For this contract the deploy used a
  2×-floor budget (157,704,000,000,000; fee deposit ≈ 0.000631 GEN), the
  register a simulation-derived budget (94,632,000,000,000; fee deposit ≈
  0.000379 GEN) and the review a simulation-derived budget
  (97,735,800,000,000; fee deposit ≈ 0.000391 GEN). Actual spend for all
  three transactions together was ≈ 0.000239 GEN (unused deposits refunded).
- `genlayer deploy` (CLI 0.40.0) hangs after printing the deployment
  parameters (known issue — no transaction is submitted). Deploy via
  [`deploy_direct.cjs`](deploy_direct.cjs) instead, which calls `genlayer-js`
  directly (`NODE_PATH=deploy-tools/node_modules node deploy_direct.cjs`).
  `live_review.cjs` does the same for the register/review writes
  (`NODE_PATH=deploy-tools/node_modules node live_review.cjs <register|review|read> --fees '<json>'`).

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm install -g genlayer@0.40.0
```

Deploy (StudioNet, gasless apart from the Studio fee deposit):

```bash
NODE_PATH=deploy-tools/node_modules node deploy_direct.cjs
```

(Prefer `genlayer estimate-fees` first and use its exact output; the fee
distribution is recorded in `deploy_direct.cjs`.)
