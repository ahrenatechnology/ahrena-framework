# Ahrena Framework

Operating artifacts for AI coding agents — rules, reference docs, skills, agents and commands — distributed as a plugin.

This is the successor to a framework that has been in production use. Most of what that framework established carries over: the clade taxonomy, the five artifact types with a declared authority hierarchy, the addressing convention, the artifact templates, and the issue-driven development flow.

What changes is scoped and deliberate:

- **One language.** English, everywhere. No parallel language trees to keep in sync.
- **Platform nomenclature.** `rules`, `docs`, `skills`, `agents`, `commands` — the names the tooling already uses.
- **A validated graph.** Artifacts reference each other through edges that CI resolves. A reference to something that does not exist fails the build.
- **Skills with bodies.** `references/` and `scripts/` alongside `SKILL.md`, so a procedure is executed rather than paraphrased.
- **Company-agnostic content.** Brand, design system and platform namespaces are parameterized or live in an overlay.
- **Development scope.** Discovery and delivery artifacts are out for now.
- **Engineering fundamentals first.** SOLID, KISS, YAGNI, clean code, DDD, module boundaries — stated as checkable conditions with thresholds, not as maxims.

## Status

Early. The `ahrena-foundation` plugin carries the self-hosting core: the five rules that define what an artifact is, what it may cost and when it is finished, the docs that explain them, the skills that create, review and enforce artifacts, the specialist that orchestrates those skills, and the gate that decides every condition the rules state.

```sh
python3 foundation/hooks/validate-artifacts.py
```

The gate takes no dependencies, so the check CI runs is the check a consumer runs.

`ahrena-engineering-fundamentals` is the second plugin and the first consumer of that core: SOLID, KISS and YAGNI alongside nine more, written as detectable conditions with a single arbitration between them, plus the reviewer that applies them to a pull request.

The language plugins — `ahrena-engineering-python`, `-typescript`, `-go` and `-rust` — each hold what is specific to one language: rules with a named detector each, references that ground them in the language's specification, skills to write, review and debug it, and a specialist agent. `ahrena-engineering-terraform` does the same for infrastructure as code, and `-aws`, `-gcp` and `-azure` for one cloud each. The executors reach a language through its writing skill, for the files they touch, and the security plugin's exposure rule, loaded before they write the first test, and through its gate and review skill afterwards. `ahrena-contributing` governs the repository rather than the code in it, as one flow from issue to trunk with two gates and a person landing the change: how an issue is opened, a change planned and its acceptance criteria traced to tests, what a branch is called, what a commit message carries, how a pull request closes its issues, how a stack of them lands, natively or run by the framework, and what may reach trunk, with a detector for each that can have one.

A plugin may reference another by the name the marketplace gives it, as `ahrena-engineering-fundamentals:docs/simplicity.md`, and that graph is acyclic. Everything else is tracked in the issues of this repository.

## Install the agency

The agency is thirteen plugins from the `ahrena` marketplace, plus one per language, infrastructure tool or cloud the repository uses.

| Plugin | What it is |
|---|---|
| `ahrena-engineering-development` | Athena, who turns an issue into a stack of reviewed pull requests, and `/install-agency` |
| `ahrena-engineering-delivery` | Themis, the PM of a round, who runs a work window of Athena sessions with Athena in round mode as its Tech Lead |
| `ahrena-engineering-frontend` | Iris, who writes a frontend plan outside-in against the approved wireframe and the project's design system; Daedalus, who draws the wireframe for approval |
| `ahrena-engineering-backend` | Apollo, who writes a backend plan inside-out, domain first, each layer test-first |
| `ahrena-engineering-data` | Clio, who writes a data plan source→product, data contract first, each layer test-first; Mnemosyne, the data-visualization specialist, who writes the charts and dashboards that read a data product, test-first |
| `ahrena-engineering-database` | Chronos (`database-specialist`), who designs, writes and diagnoses transactional persistence: each table append-only or upsert with history, its indexes, its transaction boundaries and its tenant isolation, then the migrations and adapters test-first, as its own plan; Argos routes migrations and adapters to `reviewing-persistence` |
| `ahrena-engineering-code-review` | Argos, who conducts the review: routes the lenses, publishes one verdict, loops through Erodos, lands |
| `ahrena-engineering-quality` | Erodos and the review skills: route, review, publish the verdict, apply fixes, land |
| `ahrena-engineering-fundamentals` | The language-agnostic engineering rules and the code graph |
| `ahrena-engineering-security` | Janus, the seven security review disciplines, and the rule that nothing sensitive leaves the layer that owns it |
| `ahrena-contributing` | Issue, plan, branch, commit and pull request rules |
| `ahrena-foundation` | What an artifact is, and the skills that create and review them |
| `ahrena-engineering-llm-systems` | No agent: how an LLM system is designed, built, reviewed and debugged, which Claudionor in `ahrena-foundation` loads |

The language, infrastructure and cloud plugins bring skills, not agents: an agent is a responsibility, a technology is a skill. The executors load the language skills for the code they write, Apollo among them for work in a language that is not one layer of a build, and Helios loads the Terraform and cloud skills with its own:

| Plugin | Loaded by | Skills |
|---|---|---|
| `ahrena-engineering-python` | Apollo, Iris, Clio, Chronos and Mnemosyne | `writing-python`, `reviewing-python`, and `debugging-python` for Apollo on a bug fix |
| `ahrena-engineering-typescript` | Apollo, Iris, Clio, Chronos and Mnemosyne | `writing-typescript`, `reviewing-typescript`, and `debugging-typescript` for Apollo on a bug fix |
| `ahrena-engineering-go` | Apollo, Iris, Clio, Chronos and Mnemosyne | `writing-go`, `reviewing-go`, and `debugging-go` for Apollo on a bug fix |
| `ahrena-engineering-rust` | Apollo, Iris, Clio, Chronos and Mnemosyne | `writing-rust`, `reviewing-rust`, and `debugging-rust` for Apollo on a bug fix |
| `ahrena-engineering-terraform` | Helios, and the executors that write Terraform | `writing-terraform`, `reviewing-terraform`, `debugging-terraform` |
| `ahrena-engineering-aws` | Helios | `designing-on-aws`, `reviewing-aws`, `diagnosing-aws-deployments` |
| `ahrena-engineering-gcp` | Helios | `designing-on-gcp`, `reviewing-gcp`, `diagnosing-gcp-deployments` |
| `ahrena-engineering-azure` | Helios | `designing-on-azure`, `reviewing-azure`, `diagnosing-azure-deployments` |
| `ahrena-engineering-devops` | Helios (`devops-engineer`) | `writing-pipelines`, `reviewing-pipelines`, `debugging-pipelines`, `planning-deployments` |

The installer enables the ones whose marker file sits at the repository root (`pyproject.toml`, `requirements.txt` or `setup.py`; `tsconfig.json` or `package.json`; `go.mod`; `Cargo.toml`; `main.tf`, `versions.tf`, `terraform.tf` or `.terraform.lock.hcl`; `cdk.json` or `samconfig.toml`; `cloudbuild.yaml` or `.gcloudignore`; `azure.yaml` or `host.json`; a `.github/workflows/` directory), or the ones `--language` names.

`ahrena-engineering-llm-systems` brings no agent and has no marker file: it holds how an LLM system is built, starting with the shape it takes (`docs/choosing-the-shape.md`) and whether it uses a framework (`docs/frameworks.md`), for Claudionor in `ahrena-foundation` to load. The installer enables it with `ahrena-foundation`, because Claudionor's skills come from it.

Once per machine, from the root of a repository, with no checkout and no plugin installed:

```sh
curl -fsSL https://raw.githubusercontent.com/ahrenatechnology/ahrena-framework/main/engineering/development/skills/installing-the-agency/scripts/install.py | python3 - --clean-project-installs
```

Pass options after the dash, as `python3 - --language python`. The command fetches `install.py` from the `main` branch. It enables the plugins at user scope, in `$CLAUDE_CONFIG_DIR/settings.json` or `~/.claude/settings.json`, with the `ahrena` marketplace declared `autoUpdate: true`. The first Claude Code session registers the marketplace and the next one installs the plugins. From then on Claude Code refreshes the marketplace and updates the plugins in the background after a session starts, and loads the new version at the next session or with `/reload-plugins`. Nothing pins a version: every repository on the machine uses the current `main`. In each other repository, run it again without `--clean-project-installs` (or `/install-agency`) only to write the directive.

`--clean-project-installs` removes what an earlier project-scope install left behind. Claude Code keeps one install record per repository for a plugin enabled in a repository's own settings, and that record holds the version installed then, loaded in place of the user's. The flag drops those records for the agency's plugins from `installed_plugins.json`, for every repository at once, keeping a backup beside it, and removes the `ahrena` marketplace and enabled plugins from this repository's `.claude/settings.json` and `.claude/settings.local.json`. A repository that still declares them in its own settings gets a project record again when a session opens there, so run the flag in that repository too, or remove the entries from its settings. Run it from a terminal with no Claude Code session open: a session keeps writing that file, and whether an open one writes back the records it loaded has not been checked.

`--scope project` keeps the earlier behaviour: the plugins go in the repository's `.claude/settings.json`, with no auto-update. `--platform claude|codex` limits the run to one instruction file. A repository that has only `AGENTS.md` is treated as Codex-only and skips the settings; pass `--platform claude` to write them. Once `ahrena-engineering-development` is present, `/install-agency` runs the same script, and `/install-agency --check` verifies the result without writing, failing at user scope on a marketplace without `autoUpdate` and on stale project-scope records. With no `--scope`, `--check` judges a repository that declares the marketplace in its own `.claude/settings.json` at project scope, so a repository's CI keeps checking what the repository carries.

It is idempotent: a second run changes nothing and says so. It writes:

- The user's `settings.json` (`.claude/settings.json` with `--scope project`): `extraKnownMarketplaces.ahrena` and `enabledPlugins["<plugin>@ahrena"]: true`, keeping every other key and never flipping a plugin you disabled. An existing `ahrena` entry is kept; at user scope one with the same source and no `autoUpdate` gains `autoUpdate: true`.
- A block between `<!-- ahrena:agency:start -->` and `<!-- ahrena:agency:end -->` in `CLAUDE.md` and `AGENTS.md`, for every file present, or both when neither exists.

It does not use `claude plugin marketplace add`, which rewrote an existing `ahrena` entry's ref. The manual path is still available, and the marketplace's auto-update is then turned on in `/plugin` under Marketplaces:

```sh
claude plugin marketplace add ahrenatechnology/ahrena-framework
claude plugin install ahrena-engineering-development@ahrena
# the same for each plugin in the table
```

The directive names `clio`, the data builder, which lives in `ahrena-engineering-data` with `mnemosyne`, the data-visualization specialist, and is not one of the ten. To add it, run `claude plugin install ahrena-engineering-data@ahrena`, or add `"ahrena-engineering-data@ahrena": true` to `enabledPlugins`.

## License

See [LICENSE](LICENSE).
