## ADDED Requirements

### Requirement: Authenticated practice
The service SHALL restrict questions and submissions to signed-in students and accept either username or email with a password.

#### Scenario: Anonymous visitor
- **WHEN** a guest requests questions
- **THEN** the API returns HTTP 401 and the interface offers sign-in

#### Scenario: Student returns with email
- **WHEN** a registered student signs in again with their email and password
- **THEN** their existing progress is available

### Requirement: Learning resources
The interface SHALL display free courses publicly and offer permanent free practice in seven subjects after login.

#### Scenario: Watch a lesson
- **WHEN** a guest chooses a lesson from a collection
- **THEN** its original Bilibili link is available

### Requirement: Review
The application SHALL show practice feedback after submission and give a quiz score after hand-in.

#### Scenario: Correct a mistake
- **WHEN** a student answers a previous mistake correctly
- **THEN** it disappears from their current review set

#### Scenario: Submit a quiz
- **WHEN** a student submits a completed quiz
- **THEN** the student sees their score and can review the explanations
