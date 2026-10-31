# Reviewer v4 clean text: bug classes and lens texts

Reviewer v4 is the current reviewer (code name l3.1; see [RESULTS.md](../RESULTS.md#version-names)). An agent with no
access to the data wrote the sections below. In this copy, only this heading and note are new.

## 1. BUG CLASSES

- **INPUT-EDGE**: The code does not correctly handle input at the limits of its range or form. Examples are empty, null, very large, malformed or unexpected values, and missing or wrong validation.
- **REPEAT-LIFECYCLE**: The code does not keep the state of an object correct through its full life (create, update, delete, repeat, restart, retention). Resources, records or side effects stay behind, are lost, or are applied two times.
- **CONCURRENCY**: The result depends on the timing or order of operations that can run at the same time. This includes race conditions, lost updates, missing locks and wrong ordering of async steps.
- **ERROR-PATH**: The code does not handle a failure correctly. An error is ignored, hidden, reported wrongly, or leaves the system in a partial or inconsistent state.
- **ACCESS**: A user or component gets data or actions that it must not get, or does not get data or actions that it must get. This includes missing permission checks and data exposure in responses, logs or errors.
- **CONTRACT**: Two components do not agree on the shape or meaning of data that they exchange. This includes types, schemas, API requests and responses, events and function signatures.
- **CONFIG-ENV**: The code behaves wrongly for a specific configuration, feature flag value, deployment mode or environment. A default is wrong, or one setting combination is not supported.
- **STORED-DATA**: The code does not work with data that is already stored, or a change to storage breaks old data. This includes missing or wrong migrations and incompatible formats of saved records.
- **UI-RENDER**: The user interface shows a wrong state or does not react correctly to user actions. This includes conditional rendering, loading, empty and error states, disabled controls, focus, keyboard use, layout and theming.
- **USER-TEXT**: Text that the user sees is wrong, missing, misleading or not translated. This includes wrong messages, missing translation keys and placeholder text left in the product.

## 2. LENS INTENT

You check if the pull request (PR) does the job that it says it does.
1. Read the PR title, description, linked issue and the tests that the PR adds or changes. Write down the job in one or two sentences.
2. Find every code path that must do this job (for example, each entry point, each mode, each caller). Make sure that each path does the job.
3. Find the existing code in the repository that does the same or a similar job. Compare. Report when the PR skips a step, check or case that the existing code has.
4. Check the access rules in two directions: the users or components that must get the result get it, and the users or components that must not get it do not get it.
5. Check that the PR tests prove the job. Report when a test passes but the job stays undone on a path.
Report a defect only when you can name the path, the input and the wrong result.
Do not report style, naming or design preferences.

## 3. LENS UI-TEXT

You check the frontend rendering, the interaction state and the text that users see.
1. Conditional rendering: each condition shows the correct element, and no element shows when it must not show.
2. States: loading, empty and error states show correctly and end correctly. The user is not left with a spinner, a blank area or old data.
3. Controls: disabled and enabled states agree with the real state. The user cannot start an action that must be blocked, and is not blocked from an action that must be possible.
4. Focus and keyboard: the user can reach and use each control with the keyboard. Focus goes to a correct place after open, close and submit.
5. Layout and theming: content does not overlap, overflow or become hidden at usual screen sizes and in each supported theme.
6. Text: report text that is wrong, missing or misleading, translation keys that do not exist, raw keys that show to the user, and placeholder text left in.
Report a defect only when you can name the observable wrong behaviour for a user: what the user does, what the user sees, and what the user must see.
Do not report a matter of taste or of consistency alone.
