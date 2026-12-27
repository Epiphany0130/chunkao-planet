## ADDED Requirements

### Requirement: Structured OCR extraction and parsing
The system SHALL extract text from native and scanned PDFs, detect fake text layers, preserve two-column reading order, and parse questions strictly aligned to the paper's configured sections and question count.

#### Scenario: Fake text layer detection
- **WHEN** a PDF page has embedded images covering more than 35% of the page area or primarily standalone question numbers
- **THEN** the extractor falls back to RapidOCR image recognition instead of trusting the incomplete native text layer

#### Scenario: Slot-aligned question storage
- **WHEN** a paper with 50 choices and 16 written questions is parsed
- **THEN** 66 structured question slots (sort_order 0..65) are stored for that paper without shifting answers when an individual question fails OCR

#### Scenario: Preserve human review on re-OCR
- **WHEN** an administrator triggers re-recognition on a paper that has questions marked `REVIEWED`
- **THEN** reviewed questions keep their edited stem, options, answer, and analysis while unreviewed questions are refreshed

### Requirement: Background OCR management and human review
Administrators SHALL trigger asynchronous OCR tasks, monitor progress, inspect original PDF crops side-by-side, and edit/approve structured questions.

#### Scenario: Async job tracking
- **WHEN** an administrator starts OCR for a paper
- **THEN** the API returns immediately with a queued/running job record and updates page progress asynchronously

#### Scenario: Side-by-side review
- **WHEN** an administrator opens the review workspace for a paper
- **THEN** the UI displays the cropped original PDF region on the left and editable question fields on the right, supporting next/previous, filter by `NEEDS_REVIEW`, and mark as `REVIEWED`

### Requirement: Digital exam experience for students
Signed-in students SHALL answer digitized papers with structured HTML questions by default, with full security isolation and mobile responsiveness.

#### Scenario: No answer leakage before submission
- **WHEN** a student fetches structured questions for a published paper
- **THEN** the response excludes answer keys and explanations until submission

#### Scenario: Fallback to original PDF
- **WHEN** a student clicks "原题截图" or toggles "原卷模式"
- **THEN** the UI displays the cropped original region or the full PDF viewer while preserving current answers

#### Scenario: Mobile single-question flow
- **WHEN** a student opens a digitized paper on a 390px mobile viewport
- **THEN** the page displays one question at a time with bottom navigation, a slide-up answer sheet, and zero horizontal overflow
