# EchoQA — UX Specification

**Version:** 1.0  
**Date:** December 3, 2026

---

## 1. UX Principles

EchoQA should feel like a professional developer tool rather than a generic AI chatbot.

1. **Evidence before explanation:** Show transcript and execution evidence alongside AI-generated findings.
2. **Progressive disclosure:** Keep basic testing simple; expose advanced controls when needed.
3. **Action-oriented results:** Every failure should have a clear next step.
4. **Reproducibility:** Make exact reruns easy.
5. **Minimal visual noise:** Avoid excessive cards, nested cards, and decorative charts.
6. **Clear execution states:** Users should know whether a call is queued, running, evaluating, or complete.

## 2. Visual Direction

### Brand personality
Technical, trustworthy, precise, calm, developer-focused.

### Visual system
| Element | Direction |
|---|---|
| Background | Neutral light grey or warm off-white |
| Surfaces | White |
| Typography | Clean sans-serif |
| Main text | Dark ink |
| Secondary text | Muted grey |
| Accent | Restrained electric violet |
| Success | Green |
| Warning | Amber |
| Failure | Red |
| Borders | Subtle neutral |
| Radius | Moderate and consistent |

Use consistent spacing and typography. Prioritize readable tables, timelines, and test results.

## 3. Information Architecture

### Sidebar
**Workspace**
- Overview
- Projects

**Testing**
- Agents
- Test Suites
- Scenarios
- Test Runs

**Analysis**
- Failures
- Comparisons
- Analytics

**Configuration**
- Integrations
- Settings

Keep the active project visible in the application header.

## 4. Screen Specifications

### 4.1 Overview Dashboard
**Purpose:** Show project reliability and recent activity.

Content:
- Connected agents.
- Total test runs.
- Pass rate.
- Open failures.
- Critical failures.
- Recent test runs.
- Latest regressions.
- Reliability trend.

Suggested layout:
1. Header with project selector and Run Tests action.
2. Compact KPI row.
3. Reliability trend.
4. Recent test runs table.
5. Critical failures list.

Avoid excessive charts and dashboard clutter.

### 4.2 Agent Setup
**Purpose:** Connect an existing voice agent.

Use a guided setup flow.

**Step 1 — Agent details**
- Name.
- Description.
- Project.
- Environment.

**Step 2 — Connection**
- Twilio destination phone number.
- Connection settings.
- Secure credential configuration.
- Test connection.

**Step 3 — Expected behaviour**
- What should the agent do?
- What should it never do?
- What does success look like?
- Which actions require verification?

**Step 4 — Confirmation**
- Connection status.
- Configuration summary.
- Generate Test Scenarios action.

For MVP, prioritize one fully working connection method over a menu of incomplete integrations.

### 4.3 Agent Details
Show:
- Name and connection status.
- Description and expected behaviour.
- Environment.
- Phone number or connection identifier.
- Last tested version.
- Recent test history.
- Known failures.

Actions:
- Run Test.
- Edit Configuration.
- Generate Scenarios.
- View Comparisons.

### 4.4 Scenario Generator
**Purpose:** Turn agent expectations into reusable tests.

Show agent description, an instruction field, suggested scenario categories, and a scenario-count control.

Example instruction:

> Generate tests for an appointment booking agent. Include customers changing their appointment date, providing incomplete details, interrupting the agent, requesting cancellation, and asking for human assistance.

Generated scenario table:
| Column | Description |
|---|---|
| Scenario | Test name |
| Category | Behaviour category |
| Persona | Assigned caller |
| Difficulty | Easy, Medium, Hard |
| Expected outcome | What should happen |
| Actions | Edit, duplicate, delete |

Users can select scenarios and add them to a suite.

### 4.5 Persona Editor
Fields:
- Persona name.
- Personality.
- Speaking style.
- Language.
- Speaking speed.
- Caller objective.
- Context.
- Behaviour instructions.

Show a short preview of expected caller behaviour. Keep persona editing separate from test execution settings.

### 4.6 Test Suite
Example: **Appointment Booking — Regression Suite**

Show:
- Suite name.
- Agent.
- Scenario count.
- Last execution.
- Latest pass rate.
- Scenario list.

Primary action: Run Suite.

Allow selected scenarios to run independently.

### 4.7 Test Execution
Show:
- Current scenario.
- Caller persona.
- Target agent.
- Call duration.
- Execution timeline.
- Current status.

States:
- Preparing.
- Connecting.
- Calling.
- In conversation.
- Processing recording.
- Evaluating.
- Completed.

Do not fabricate live updates if the backend cannot provide them. Display only states supported by real execution events.

### 4.8 Test Results
Header:
- Overall result.
- Agent and version.
- Test suite.
- Execution date.
- Duration.

Metrics:
- Passed scenarios.
- Failed scenarios.
- Inconclusive scenarios.
- Critical failures.

Scenario table:
- Scenario.
- Status.
- Evaluation score.
- Failure category.
- Severity.
- View details.

Allow filtering by result and severity.

### 4.9 Failure Investigation
This is a hero screen for EchoQA.

Header:
- Failure title.
- Severity.
- Agent/version.
- Scenario.
- Status.

Main content:

**Conversation evidence**
- Audio recording and playback controls.
- Conversation timeline.
- Speaker-separated transcript.
- Relevant timestamps.

**Failure analysis**
- Expected behaviour.
- Actual behaviour.
- Failure explanation.
- Evidence references.
- Root-cause hypothesis.
- Suggested investigation.

Example:

**Failure: False booking confirmation**

Expected: The agent confirms a booking only after receiving a successful booking response.

Actual: The agent told the caller the booking was confirmed, but the booking API returned an error.

Evidence:
- Booking request returned an error.
- Agent response at the final conversation turn claimed success.

Severity: High.

Suggested investigation: Check how the agent handles failed booking responses and whether it distinguishes a submitted request from a confirmed booking.

Primary action: **Convert to Regression Test**

Secondary actions:
- Rerun Scenario.
- Mark as Reviewed.
- Add Internal Note.

Failure explanations must link to the actual transcript turns or integration events supporting them.

### 4.10 Regression Test
After selecting Convert to Regression Test:
1. Show the generated test definition.
2. Allow editing expected behaviour.
3. Select the target agent/version.
4. Save to an existing or new suite.
5. Offer Run Test.

After rerun, show original result, latest result, pass/fail, behaviour differences, and evidence.

### 4.11 Version Comparison
Show two versions side by side.

Metrics:
- Pass rate.
- Task completion.
- Critical failures.
- Average latency.
- Scenario-level regressions.

Scenario status:
- Fixed.
- Newly introduced.
- Unchanged.
- Inconclusive.

Clearly disclose differences in test conditions.

### 4.12 Integrations
For MVP, Twilio is the first fully supported integration.

Show:
- Connection status.
- Configured phone number.
- Credential status.
- Last successful connection.
- Connection validation.
- Disconnect action.

Do not present planned integrations as functional until implemented.

## 5. Primary User Journeys

### Journey A — First Test
1. Sign up.
2. Create workspace.
3. Create project.
4. Add voice agent.
5. Configure Twilio connection.
6. Validate connection.
7. Describe expected behaviour.
8. Generate scenarios.
9. Select scenarios.
10. Run test.
11. View results.

### Journey B — Failure Investigation
1. Open Test Runs.
2. Select a failed run.
3. Open a scenario result.
4. Listen to recording.
5. Inspect transcript.
6. Review evaluation evidence.
7. Read failure explanation.
8. Convert to regression test.
9. Save test.
10. Rerun.

### Journey C — Verify a Fix
1. Developer updates the voice agent.
2. Select the failed regression test.
3. Select the new agent version.
4. EchoQA executes the same scenario.
5. Evaluation runs.
6. EchoQA compares old and new results.
7. Developer reviews whether the issue was fixed.

## 6. UX States

Every important screen should support:
- Initial empty state.
- Loading state.
- Successful state.
- Error state.
- Partial state.
- No-results state.
- Permission-denied state.

Suggested copy:

**No agents:** “You haven't connected a voice agent yet. Connect your first agent to start testing.”

**No scenarios:** “Generate realistic caller scenarios from your agent's purpose and expected behaviour.”

**No failures:** “No failures detected in this test run. Review individual scenario results for details.”

**Failed connection:** “EchoQA couldn't connect to the configured agent. Check the phone number and connection settings. This attempt was not evaluated as an agent failure.”

## 7. UX Acceptance Criteria

- A new user can connect an agent without support.
- Current project and agent are clear in the header.
- A test result opens directly from a test run.
- A failure can be traced to conversation evidence.
- Users can play recordings and inspect transcripts.
- Users can create regression tests from failures.
- Users can rerun saved scenarios.
- Execution and evaluation states are distinct.
- Failed connections are not shown as failed conversations.
- Important actions require confirmation when they may affect real systems.
