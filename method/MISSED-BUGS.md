# Missed bugs of sets 2 and 4, by the fact a reviewer needed

This is the data behind the page [What limits the reviewer](WHAT-LIMITS-THE-REVIEWER.md).

- **Items:** the 37 of 58 bug PRs in sets 2 and 4 where none of the first 7 alerts of reviewer v4 named the bug.
- **Question:** which fact did a reviewer need to see the bug, and was that fact public before the PR merged?
- **Method:** one model agent (Claude Opus 5.5) read each later fix and the bug PR diff, then searched the web.
  Dates came from docs history, issue dates and web-archive copies. It used only the hit flag of the judge.
- **Limits:** one model agent, no second grader, no human check. The sort was made after the results were known.
  All 58 PRs were used for design. Treat this as a hypothesis, not a result.
- **Traced:** v4 had the right idea on this PR and lost it in a later step. On these 8 PRs the main loss is not a missing fact.

## Counts

| Group | PRs | Traced |
|---|---|---|
| Intent: a design, wording or product decision that is not written down in public | 18 | 4 |
| A fact that was not public when the PR merged | 3 | 0 |
| No outside fact: code, load or deployment reasoning | 7 | 1 |
| A public outside fact, hard to find from the PR | 5 | 1 |
| A public outside fact, a search term in the PR leads to it | 4 | 2 |
| Total | 37 | 8 |

Of the 18 intent PRs, 11 are design, layout or wording, and 7 are product decisions or internal rules.

## Relation to the ceiling analysis

[RESULTS.md section 5](RESULTS.md#5-ceiling-analysis-of-set-2-misses-internal-triage-not-a-result) sorted 11 set-2 misses
with another question: where is the information? It found 6 that need code in the repo outside the diff. Both can be
true: the code shows what the system does, and the intent says what it must do. One test of more repo context (v6, an
explorer brief) found the needed fact in 0 of 6 briefs.

## All 37 PRs

| PR | Set | Group | Fact that a reviewer needed (one line) | Traced |
|---|---|---|---|---|
| [40337](https://github.com/n8n-io/n8n/pull/40337) | 2 | Intent | The project dropdown must follow the agent that the user picked (design) |  |
| [39169](https://github.com/n8n-io/n8n/pull/39169) | 2 | Intent | Dropdown width and icon overlap (layout) |  |
| [39454](https://github.com/n8n-io/n8n/pull/39454) | 2 | Intent | The limited-mode banner must be possible to close (UX) |  |
| [39919](https://github.com/n8n-io/n8n/pull/39919) | 2 | Intent | Hide the checklist during build and when the agent cannot run (UX) |  |
| [42531](https://github.com/n8n-io/n8n/pull/42531) | 4 | Intent | Icon and list alignment (layout) |  |
| [34925](https://github.com/n8n-io/n8n/pull/34925) | 4 | Intent | Width of the empty-state box (layout) |  |
| [34317](https://github.com/n8n-io/n8n/pull/34317) | 4 | Intent | Expanded canvas groups must show above sticky notes outside the group (design) | yes |
| [41576](https://github.com/n8n-io/n8n/pull/41576) | 4 | Intent | Copy and links (wording) |  |
| [42315](https://github.com/n8n-io/n8n/pull/42315) | 4 | Intent | H1 size (design) |  |
| [41989](https://github.com/n8n-io/n8n/pull/41989) | 4 | Intent | The project moves into the name cell (design) |  |
| [41991](https://github.com/n8n-io/n8n/pull/41991) | 4 | Intent | Tooltip anchor (layout) |  |
| [34733](https://github.com/n8n-io/n8n/pull/34733) | 2 | Intent | Hide a test trigger node (product decision) |  |
| [39935](https://github.com/n8n-io/n8n/pull/39935) | 2 | Intent | Report a SAML email mismatch, 'by decision' (product decision) | yes |
| [38698](https://github.com/n8n-io/n8n/pull/38698) | 2 | Intent | The retry response must not show execution data without read scope (internal rule) | yes |
| [39535](https://github.com/n8n-io/n8n/pull/39535) | 2 | Intent | Tag policy for a selective Apply (internal rule) |  |
| [42538](https://github.com/n8n-io/n8n/pull/42538) | 4 | Intent | The limit rule must be the billing rule for one mode (product rule) |  |
| [42815](https://github.com/n8n-io/n8n/pull/42815) | 4 | Intent | An error after approval must return the approved plan (product decision; a human reviewer already asked for this) |  |
| [39075](https://github.com/n8n-io/n8n/pull/39075) | 4 | Intent | A finished thread must not wake and replay tool calls (internal rule; a human reviewer already named this bug) | yes |
| [38681](https://github.com/n8n-io/n8n/pull/38681) | 4 | Public only later | Advice that became public one day after the merge |  |
| [42076](https://github.com/n8n-io/n8n/pull/42076) | 4 | Public only later | Upstream issue opened 2 days after the merge |  |
| [41398](https://github.com/n8n-io/n8n/pull/41398) | 2 | Public only later | One MCP client hides a tool with this name (no public source found) |  |
| [42112](https://github.com/n8n-io/n8n/pull/42112) | 4 | No outside fact | n8n Cloud does not set the host value that the PR reads (deployment) |  |
| [42216](https://github.com/n8n-io/n8n/pull/42216) | 4 | No outside fact | The system channel has no plan route, so the read gives 404 (code and deployment) |  |
| [41957](https://github.com/n8n-io/n8n/pull/41957) | 4 | No outside fact | The dropdown emits only a search event (code in the repo) |  |
| [36558](https://github.com/n8n-io/n8n/pull/36558) | 2 | No outside fact | A closure keeps run data in memory (reasoning about code in the repo) |  |
| [40106](https://github.com/n8n-io/n8n/pull/40106) | 4 | No outside fact | Prune holds the SQLite write lock on big tables (load) | yes |
| [35075](https://github.com/n8n-io/n8n/pull/35075) | 4 | No outside fact | One retire batch per pass falls behind (load) |  |
| [40727](https://github.com/n8n-io/n8n/pull/40727) | 4 | No outside fact | Tool search does not match names with dashes (the vendor docs do not state it) |  |
| [40891](https://github.com/n8n-io/n8n/pull/40891) | 2 | Public, hard | pg-types parsers are process-wide (docs state it, far from the diff; label doubtful) |  |
| [38283](https://github.com/n8n-io/n8n/pull/38283) | 2 | Public, hard | The n8n MCP server gives agents tools that change agents (n8n docs; the diff does not name MCP) | yes |
| [36716](https://github.com/n8n-io/n8n/pull/36716) | 2 | Public, hard | A transport can fail during connect, so listeners must exist first (Node.js docs) |  |
| [40547](https://github.com/n8n-io/n8n/pull/40547) | 2 | Public, hard | A no-argument RPC POST needs a JSON body (an issue in another project) |  |
| [39976](https://github.com/n8n-io/n8n/pull/39976) | 4 | Public, hard | Managed Redis can enforce cluster slots behind one endpoint (cloud docs, term not in the PR) |  |
| [34680](https://github.com/n8n-io/n8n/pull/34680) | 2 | Public, easy | nodemailer takes an array for to, cc and bcc (nodemailer docs) | yes |
| [43550](https://github.com/n8n-io/n8n/pull/43550) | 4 | Public, easy | Some OpenAI models work only on the Responses API (OpenAI model page) | yes |
| [40520](https://github.com/n8n-io/n8n/pull/40520) | 2 | Public, easy | PostgREST OpenAPI output drops serial defaults (PostgREST issue) |  |
| [40396](https://github.com/n8n-io/n8n/pull/40396) | 4 | Public, easy | A PostHog experiment counts a user only after an exposure event (PostHog docs) |  |
