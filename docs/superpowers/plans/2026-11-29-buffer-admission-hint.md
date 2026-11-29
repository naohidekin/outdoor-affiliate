# Buffer admission hint implementation plan

1. Add strict offline client contract tests, then implement the disabled-by-default fixed local CLI adapter.
2. Add Runtime eligibility tests for initial, due, rejected and exact-two recovery cases.
3. Insert the smallest pre-claim registration and post-result best-effort clear hooks without changing Buffer budgets, approvals, claims or retry behavior.
4. Run the focused client and Buffer suites, inspect the diff, and commit the isolated branch. Root contract constants remain unset.
