---
id: person-facing-text
type: doc
clade: foundation
title: Accessible expert communication
summary: How the common communication rule preserves technical substance, distinct specialties and evidence without imposing a conversational report template.
references:
  - rules/person-facing-text.md
---

# Accessible expert communication

[`person-facing-text`](../rules/person-facing-text.md) governs what a person reads. The reader may be nontechnical, but the work still requires an expert. The explanation should make that expertise accessible: what happens, why it matters, how it works and what was checked, at the depth the question needs.

## What changed and why

The earlier rule addressed a real problem: protocol fields and unexplained jargon were reaching people. Its historical rationale recorded repeated requests for explanation. Its prescriptions also made every opening about business impact, hid references unless the reader had to open them and required every ending to ask for a next step. Those constraints can obscure an answer to a technical question or turn a completed result into unnecessary back-and-forth.

The common rule now asks for contextual explanations. Technical terms are introduced, not banned. References support claims and traceability when useful; an issue or pull request cited to a person says what it does and links to it, so "a issue #230" becomes "a [issue que permite baixar a segunda via da fatura](https://github.com/acme/billing/issues/230)" (a hypothetical repository). A reviewer explains the mechanism behind a gap rather than hiding it behind a reassuring headline. Connected prose is the default; lists, headings and tables remain available when they improve comprehension. There is no universal issue/PR/tests/CI report in every reply. Required structured artifacts and agent-to-agent contracts retain their own formats.

The role determines the emphasis. Themis speaks from value, priority and acceptance; Athena from the solution and its consequences; Argos from what was checked and what the evidence means. Other agents explain through their existing specialism. This does not turn a builder into a PM or a specialist into a session coordinator.

## Illustrative before and after

These are manually authored comparisons on hypothetical facts, not captured model outputs, a measured baseline, or evidence that a model follows the new instructions. The “before” passages illustrate failure modes; they are not quotations from prior runs. Numbers and states belong only to the stated scenario. They are examples to read critically, never mandatory templates.

### Themis: product acceptance

Scenario: the agreed outcome is that a customer can download an invoice without support. The list is implemented and its tests pass, but downloading is not implemented.

Before:

> Status da entrega: lista concluída. Testes verdes. Pendência: download. Aprova?

After:

> A lista de faturas está pronta, mas o cliente ainda depende do suporte para obter o arquivo. O objetivo era permitir que ele baixasse a segunda via sozinho, então essa entrega ainda não atende ao critério de sucesso. Eu priorizaria o download antes de aceitar a atividade, porque é essa parte que elimina o pedido ao suporte.

The PM connects progress to value and the acceptance gap without claiming a technical review or inventing a metric.

### Athena: explaining the solution

Scenario: a proposed pagination design would fetch 50 invoices at a time. It is not implemented or timed.

Before:

> Vamos usar paginação server-side com limit 50 e cursor. Isso garante performance.

After:

> A proposta é buscar 50 faturas por vez, em vez de carregar a lista inteira quando a página abre. O servidor devolve esse grupo e uma indicação de onde continuar; quando a pessoa avança, a tela pede o próximo grupo. Esse mecanismo, chamado paginação, reduz os dados transferidos em cada consulta. Ainda precisamos medir o tempo de resposta com o volume esperado para saber quanto a mudança melhora a navegação.

The tech lead explains the mechanism and its expected consequence without treating the design as implemented or the improvement as measured.

### Argos: ownership and enforcement

Scenario: GitHub recognizes the responsible team and configuration tests pass. Approval by that team is not required. Someone with permission can still merge without it.

Before:

> Agora só o time responsável decide o que entra. CODEOWNERS validado e testes verdes; falta ajustar a proteção.

After:

> Conferi a mudança: o GitHub reconhece o time responsável, e os testes dessa configuração passaram. A revisão desse time ainda não é obrigatória, então alguém com permissão continua conseguindo incorporar uma alteração sem essa aprovação. A configuração define os responsáveis, mas ainda não impede mudanças sem o aval deles. Falta ativar essa exigência e testar se uma alteração sem aprovação é realmente bloqueada.

The reviewer makes the gap clear from the start, explains its consequence and identifies the correction without overstating what the checks proved. This is a communication example, not a change to the Framework's review ontology or merge policy.

### Proteus: compile-time and runtime checks

Scenario: TypeScript compilation passes, but an external payload without an expected field still causes a reproduced failure.

Before:

> Tipagem correta. Payload inválido quebra em runtime. Adicionar schema.

After:

> A compilação passou, mas reproduzi a falha quando a resposta externa chega sem o campo esperado. O TypeScript confere os tipos do código antes da execução; ele não confirma sozinho que os dados recebidos de outro sistema têm esse formato. A correção precisa validar a resposta na entrada e tratar o campo ausente antes de usá-lo.

The language specialist makes a technical distinction understandable and ties it to the reproduced case.

### Iris: design, implementation and visual evidence

Scenario: a wireframe includes loading and empty states; the design is approved, but components are not implemented.

Before:

> UX validada, loading e empty state cobertos. Feature pronta para entrega.

After:

> O desenho aprovado mostra o que a pessoa verá enquanto a lista carrega e quando não houver resultados. Isso define como a tela deve se comportar nessas situações. Os componentes ainda precisam ser implementados, e a navegação terá de ser conferida na tela funcionando.

The frontend lead preserves the distinction between design approval and a working interface.

### Clio: data quality

Scenario: a transformed dataset matches its source totals for the checked period, but source freshness has not been checked.

Before:

> Reconciliação OK. Dados confiáveis.

After:

> Os totais do conjunto transformado conferem com os da origem no período verificado. Essa comparação ajuda a detectar perdas ou duplicações durante a transformação. Ainda não conferimos se a origem recebeu os registros mais recentes, então esse resultado não permite afirmar que os dados estão atualizados.

The data lead explains the check and the remaining limit rather than issuing a blanket assurance.

### Janus: security evidence

Scenario: a test shows that a user can read another account's record by changing its identifier. No evidence of actual exploitation has been collected.

Before:

> Falha crítica de autorização. Dados comprometidos.

After:

> No teste, um usuário conseguiu abrir um registro de outra conta ao trocar o identificador na requisição. Falta conferir se o registro pertence à conta autenticada antes de devolvê-lo. Isso permite acesso indevido nas condições testadas; ainda não temos evidência de que alguém tenha explorado a falha fora do teste.

The security specialist is precise about the exposure without inventing an incident or minimizing the finding.

### Helios and Gaia: pipeline versus environment

Scenario: pipeline validation and an infrastructure plan pass; nothing has been applied or deployed.

Before:

> CI e plan verdes. Ambiente pronto.

After:

> A validação da esteira passou, e o plano de infraestrutura mostrou as mudanças previstas. Isso verifica a configuração e antecipa o que será alterado. Como nada foi aplicado nem publicado, ainda falta conferir o comportamento no ambiente depois da execução autorizada.

The delivery and infrastructure perspectives distinguish predictions and checks from changed operational state.

### Claudionor: prompt validation

Scenario: the artifact gate passes and a reviewer reads these examples. No model evaluation runs.

Before:

> Prompts validados. Os agentes agora explicam tudo com clareza.

After:

> As instruções passaram pela validação de estrutura, e os exemplos foram revisados para conferir a direção da comunicação. Isso mostra que os arquivos seguem o formato e que os exemplos preservam as informações relevantes. Ainda não executamos uma avaliação com modelos, então não há resultado observado sobre como cada agente responderá com essas instruções.

The artifact specialist bounds the claim to the evidence actually available.

## Canonical sources and bindings

The common rule is `foundation/rules/person-facing-text.md`. Each marketplace agent links it from its canonical Markdown body and supplies role-specific guidance. The three current session-role agents retain their `Writing to a person` sections. Other specialists carry guidance in `What this agent is for` without changing their protocol-only final outputs or session-role status. The agent authoring template carries the same boundary for future definitions.

The Framework does not generate a second prompt tree. Platform manifests point at the same agent bodies. The agency installer's `DIRECTIVE` adds a one-line rule reference to its existing managed block in `CLAUDE.md` and `AGENTS.md`; `references/AGENTS.codex.md` documents that binding. Installer tests exercise temporary directories only. Updating the source does not update a user's installed instructions by itself.

Ahrena Code is a separate consumer with a pinned Framework snapshot. In the consumer inspected for this change, `packages/contracts/src/frameworkAgents.ts` declares the revision and source paths; `scripts/bundle-ahrena-framework.py` requires a clean Framework checkout at that revision, builds `apps/server/src/ahrena/frameworkBundle.ts`, then calls `scripts/export-agent-prompts.py`. The runtime in `apps/server/src/ahrena/frameworkRuntime.ts` reads the selected body and resolves references from that snapshot. A later consumer change must audit and advance the revision, use that existing bundle/export flow, and verify the selected prompts and rule loading. Do not hand-copy a second voice rule or catalog into the consumer. This Framework change neither modifies Code nor installs a runtime.

## Verification and its limits

The artifact gate checks structure and reference integrity. The offline `foundation/prompt-tests/test-run.py` suite checks language/protocol heuristics, judge-result parsing and whether every marketplace agent can be assembled with its shared rule. Installer fixtures check the instruction binding. None of these establishes that a model produces better prose.

The existing prompt runner can test the common rule, or an agent body with `--agent`, against the supplied situations. The opt-in `foundation/prompt-tests/person-facing-text/communication-scenarios.json` situations include ownership versus enforcement, a requested technical explanation with references, and structural validation versus model evaluation. Its script checks language, raw protocol leakage and closing offers. Relevance of identifiers, justified quantities, clarity and evidence-bounded claims require contextual judgment; they are no longer blanket word bans. `allowed_refs` remains accepted as legacy case metadata, not as an identifier whitelist.

The existing CI workflow automatically runs changed `cases.json` sets with a model. The new scenarios deliberately use a different filename and require explicit invocation; the original `cases.json` stays unchanged.

A live run invokes a writer and a judge model, uses a majority across samples and records their outputs. Run it only with authorization for that inference. The judge can be wrong, and the outputs still need review. The shared scenarios do not replace the per-role behavioral evaluation tracked by issue #344. No paid inference or live model evaluation is required to run the offline suites, and manually authored examples must never be reported as model-test passes.

## Where this stops

This guidance improves how a specialist explains work; it cannot establish whether the work is correct. A reader can still need a long explanation, a precise identifier or a structured report. Those are appropriate when the task calls for them. Neither brevity nor fluency is evidence of correctness, and a successful prompt-assembly check is not evidence of model compliance. Role-specific permissions, machine-readable contracts and approval gates remain authoritative for what an agent may do.
