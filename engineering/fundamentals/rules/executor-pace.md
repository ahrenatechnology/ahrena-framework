---
id: executor-pace
type: rule
clade: engineering
subclade: fundamentals
title: How an executor reads, tests, blocks and reports
statement: An executor batches independent reads in one shell call, runs only the plan's tests in the background to a log, returns BLOCKED within a minute, writes short.
enforcement: judgment
references:
  - docs/executor-pace.md
---

# How an executor reads, tests, blocks and reports

An executor is an agent that writes a plan on its branch: `apollo` of `ahrena-engineering-backend`, `iris` and `daedalus` of `ahrena-engineering-frontend`, `chronos` of `ahrena-engineering-database`, `clio` and `mnemosyne` of `ahrena-engineering-data`, and `helios` of `ahrena-engineering-devops`. [`docs/executor-pace.md`](../docs/executor-pace.md) says what each condition below was measured against.

## Conditions

Decided by a reviewer reading the executor's tool calls and messages.

1. **Independent reads go in one shell command.** Two or more reads whose inputs do not depend on each other's output (files, `gh issue view`, `git log`, `git diff`, a directory listing) run in one shell command, joined with `;` or `&&` and with a separator printed between them where the outputs would run together, or in one batch of parallel tool calls where the platform offers it. Two consecutive calls that each read one thing, the second not using the first's output, violate this.
2. **A test run goes to the background while there is editing to do.** When the executor has an edit to make that does not depend on a run's result, it starts the plan's test command in the background with its output written to a log file (`<command> > <log> 2>&1 &`, or the platform's background run with its output file), makes the edit, and reads the log afterwards. The log is written outside the checkout (the session's temporary directory) or to an ignored path, and is never staged. The red and green runs it reports are read from that log. A run started in the background is finished and its log read before the executor returns, so nothing is left running behind its last message. A test run in the foreground while an independent edit waits violates this.
3. **Locally, only the tests the plan touches.** The executor runs the tests of the files and layers the plan writes, selected by path, test name or marker, and the gate its writing skill names on the paths written. The full suite is CI's. A local run of the whole suite violates this, unless the plan's done command is the whole suite, or the project's runner cannot select tests, which the output then says.
4. **`BLOCKED` within about one minute.** A blocker the executor cannot clear inside its plan and brief (a missing input, a permission or credential it lacks, work another executor owns, tests already red at `base`, a push the remote refuses, a tool the project does not have) is returned as `BLOCKED`, naming it, within about 60 seconds of the tool result that showed it. Working around it violates this: stubbing out or skipping a check, changing code outside the plan, installing a tool the project does not declare, or running the same failing command a second time unchanged.
5. **Short messages.** Text between tool calls is one sentence of at most about 25 words, or none. The final message is the `## Output` block alone, and each run in it is its command and its summary line, never the log. A message that restates the plan, the procedure or the diff violates this.

## Where this stops

**A read that needs another's result is sequential.** Condition 1 batches only reads that do not depend on each other; the path a search returns is read after the search.

**A red run the next edit depends on is waited for.** In test-first work the code is written after the red run has failed for the right reason; condition 2 sends to the background only a run whose result the next edit does not need.

**It does not bind a coordinator or a reviewer.** Athena of `ahrena-engineering-development` and Argos of `ahrena-engineering-code-review` keep their own budgets in their definitions.

**Explaining to a person is not a short message.** When a person opened the session and asks for an explanation, [`person-facing-text`](../../../foundation/rules/person-facing-text.md) of `ahrena-foundation` governs that text; condition 5 still governs the protocol returned to a caller.

**Nothing here is decided by a script.** Every condition reads the order, timing and text of tool calls, which only the session's transcript holds. The transcript stays on the machine that ran the session and never reaches the tree or the forge, the two places `enforced-in` lets a hook run, so CI could not run a check on it.
