## ADDED Requirements

### Requirement: Administrator lifecycle
Only administrators SHALL upload complete PDFs, edit drafts or change visibility.

#### Scenario: Hidden draft
- **WHEN** an administrator saves an unpublished exam
- **THEN** a student cannot list it or retrieve its file

#### Scenario: Preserve past runs
- **WHEN** a paper has already received a submission
- **THEN** deletion and changes to its answer structure and key are rejected

### Requirement: Full paper practice
Signed-in students SHALL choose a paper by year and title, view the original and submit answers in order.

#### Scenario: Keyed submission
- **WHEN** a student submits a completed answer array
- **THEN** the server grades only the keyed single-choice section and stores the original written answers

#### Scenario: No verified key
- **WHEN** a paper has no choice key
- **THEN** a submission records the responses without assigning a numeric score

#### Scenario: Private review
- **WHEN** a student reopens the latest submitted paper
- **THEN** only that student's latest submission for that paper is returned
