# Feature Specification: One prep file per call

**Feature Branch**: `004-one-prep-file` · **Created**: 2026-12-22 · **Status**: Ready · **Plan**: [docs/upgrade-plan.md](../../docs/upgrade-plan.md)


## User Scenarios & Testing

### User Story 1 - Prep exists for every call without asking (Priority: P1)
On 12-22 `callbriefs.py --list` skipped "Interview with Acmevision", so no pack was built until Eagle built it by hand. Every calendar call gets its prep file, brief and pack at T-60.

**Independent Test**: for the next three calendar interviews the prep file exists at T-60 with no agent action.

### User Story 2 - The prep copies what engineers report (Priority: P1)
Tyler 12-22: prep is not built from his career bank. It copies the questions and answers engineers report publicly for that company and role (Reddit, Glassdoor, Blind, Greenhouse/posting text), keeping their wording, with every claim true of Tyler; where he lacks a thing, the answer is "how I'd do it". Technical questions come first.

### User Story 3 - One file, everyone reads it (Priority: P1)
Today three copies drift (repo `resume/tyler/prep/*.json`, `~/.local/state/eagle-live-display/prep/*.json`, the Eagle Eye card): 6 questions in one, 12 in another. One file; the prep display, the copilot pack and Eagle Eye read it.

### Edge Cases
- A call with no public reports for the company: use reports for the same role at similar companies, labelled as such.
- A call moved on the calendar: the prep follows the event id.

## Requirements
- **FR-001**: Each call has its own folder `prep/<event-id>/`: `prep.json` (questions technical first, answer per question, source URL per question), `company.md`, `posting.md`, `reported-qa.md` (what engineers report, with links), `notes.md`. The copilot pack is built from the whole folder (Tyler 12-22: "each call, each interview to have its own set of files").
- **FR-002**: Research step fills questions and answers from public reports with source links.
- **FR-003**: The prep display, the copilot pack and the Eagle Eye card read this file; the other copies are deleted.
- **FR-004**: The brief builder lists every calendar event with a person, or "interview", "call" or "screen" in the title.
- **FR-005**: Build at T-60 and refresh at T-10.

## Success Criteria
- **SC-001**: Three interviews in a row prepped at T-60 automatically.
- **SC-002**: Display and copilot show the same questions in the same order.
- **SC-003**: Every answer has a source link.

## Assumptions
- Eagle Eye's card change is a small read in the Architect's Eagle Eye; Eagle sends the file format.
