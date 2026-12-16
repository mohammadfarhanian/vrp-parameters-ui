# Verification notes

## Scope

Original source: `098da02510666492d5a2857379a43133e6d089c4`.

Final UI implementation checkpoint: `7d5acde` (16 December 2026).
Reference local environment: Linux, Python 3.12.15, uv 0.13.4, Streamlit 1.68.0 and Pydantic 2.14.4 (baseline and verified configuration phases).

## Recorded local results

| Check | Result | Scope |
| --- | --- | --- |
| Original functional smoke checks | Pass | Original commit, isolated demo |
| Invalid configuration and persistence defect probes | Eight defects reproduced | Original commit, isolated demo |
| Regression suite | 101 passed | `7d5acde` implementation checkpoint |
| Ruff lint and formatting | Pass | `7d5acde` implementation checkpoint |
| Lockfile consistency | Pass | `7d5acde` implementation checkpoint |
| Original seed and parameter definitions | Unchanged | Compared against original commit at `7d5acde` |
| Clean locked installation | 101 tests passed | Final release candidate |
| Docker build, health and non-root execution | Pass | Final release candidate |
| Docker configuration and history persistence after recreation | Pass | Final release candidate |
| Docker reset and isolated resource cleanup | Pass | Final release candidate |
| Sticky save toolbar | Visually accepted | Final UI, local browser |

These are recorded developer-side results, not an independent certification. The final clean installation and Docker acceptance were repeated successfully on 16 December 2026. Remote CI has passed. Remaining manual browser checks are not independently verified in this record.

## Regression progression

The original repository had no dedicated automated suite. The cleanup introduced validation tests (32 passing), persistence tests (51 total), configuration and export tests (88 total), Streamlit interaction tests (96 total), and review-dialog and sticky-toolbar regression checks (101 total).

The original seed and parameter definitions were preserved. Runtime configuration was removed from Git tracking without deleting the local data file.

## Acceptance boundaries

The tests establish behavior for the covered cases, including cooperating local repository instances, rejected stale revisions, failure cleanup, inheritance and explicit save workflows. They do not establish distributed consistency, tamper-proof auditing, full crash durability, or production performance. Screenshots must come from the running fictional demonstration; they are not generated mockups.


## Final release acceptance

- Clean Python 3.12.15 environment: PASS
- Dependency compatibility and lockfile: PASS
- Automated regression tests: 101 passed
- Ruff lint and formatting: PASS
- Five genuine application screenshots: PASS
- README screenshot references and PNG integrity: PASS
- Final Docker image build: PASS
- Non-root execution and HTTP health: PASS
- Local-only host port binding: PASS
- Runtime initialization and configuration saves: PASS
- Configuration and history survive container recreation: PASS
- Container reset and isolated resource cleanup: PASS
- Original seed and parameter definitions unchanged: PASS

The recorded Docker build took 77 seconds on the reference
development machine. This is an observed build duration,
not a performance benchmark.

Remote GitHub Actions verification: PASS.
Publication authorization must be established separately
from automated confidentiality checks.


## GitHub Actions verification

Verified release candidate: `eed6fc6`.

- [Push workflow](https://github.com/mohammadfarhanian/vrp-parameters-ui/actions/runs/49748114437): PASS (54 seconds)
- [Pull request workflow](https://github.com/mohammadfarhanian/vrp-parameters-ui/actions/runs/49748119634): PASS (49 seconds)

Both quality checks completed successfully.
