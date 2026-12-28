# Changes

The newest version is first. The version is the one of this repository. The reviewer has its own version names
(v1 to v8), which [RESULTS.md](https://github.com/otherland1312/agentic-pr-review-lab/blob/main/method/RESULTS.md#version-names) explains. The research is in progress, so the version stays below 1.0.

## 0.1.0, 28 December 2026

The first release: the reviewer, the test bench and all results so far.

- **Main result:** on 34 unseen PRs, each with a bug that got through review, the multi-agent reviewer v4 named the bug on 14 and one plain agent on 11. The test is too small to show a difference (p = 0.375). The plain agent costs about one sixth as much. A model judged the hits, and no human has checked them yet.
- **Check it yourself:** one row per PR for the main result with a script that recomputes it, the freeze records with a hash check, and one hit explained step by step.
- **Four n8n workflows:** multi-agent review, CI with a one-call review, risk check, and bug attribution. They write local drafts and post nothing to GitHub.
- **Failures:** each attempt with its idea, result and cost, and a sort of the missed bugs by the fact that a reviewer needed.
- **Corrected claims:** the sort of the missed bugs is a hypothesis, and the main result does not say that the two reviewers are equal. An audit fault that worked against the plain agent is described.
- **Ticket context:** the live workflow can add a linked ticket to the reviewer's input. This is not measured, because most n8n tickets are private.
- **New in the repository:** a shorter README with a part "Try it", own pages for the attempts, the limits of the reviewer and the related research, quick checks on each push, tests on the oldest and newest supported Python, and releases made from tags.
