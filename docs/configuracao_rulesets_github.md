# Configuração dos GitHub Rulesets e Auto-Merge da Organização (`aresta-climb`)

Este guia documenta a configuração canônica dos **Repository Rulesets**, das opções de merge e da automação de `/approve` e `/aprovar` em todos os repositórios públicos da organização `aresta-climb`.

---

## 1. Configurações Gerais de Repositório (Todos os Repositórios Públicos)

Em **Settings → General → Pull Requests** de todos os repositórios (`aresta-climb/.github`, `aresta_app`, `aresta_backend`, `arestaclimb.com`, `fixalog`, `umami`, `aresta_api` e `aresta_db`):

- [x] `allow_auto_merge: true` (habilita o GitHub Auto-Merge nativo para `/approve` e `/aprovar`; no `aresta_db` mantém-se o integrador dedicado `pr-integrator.yml`).
- [x] `delete_branch_on_merge: true` (remove automaticamente a branch após a integração do PR).

---

## 2. Automação de `/approve` e `/aprovar`

O workflow reutilizável [`.github/workflows/auto-merge-approve.yml`](../.github/workflows/auto-merge-approve.yml) permite que qualquer mantenedor com permissão efetiva de escrita (`admin` ou `write`, incluindo `maintain`) comente em linha própria:

- `/approve` ou `/aprovar` — ativa o GitHub Auto-Merge nativo com método padrão `merge` (ou realiza merge imediato se todos os checks já estiverem `CLEAN`).
- `/approve squash`, `/aprovar squash`, `/approve rebase`, `/aprovar rebase` ou `/aprovar merge` — sobrescreve o método de merge para aquele PR.

Regras de segurança aplicadas em todos os repositórios:
- Verificação real de permissão na API `/repos/{owner}/{repo}/collaborators/{user}/permission`.
- Trava explícita ao `head_sha` atual (`commit_id` na revisão, `expectedHeadOid` no Auto-Merge e `--match-head-commit` no merge imediato).
- `dismiss_stale_reviews_on_push: true` nos rulesets (qualquer commit novo enviado após a aprovação invalida a revisão e trava o Auto-Merge).
- Recusa explícita em PRs em rascunho (*Draft*) ou com conflitos de merge.

---

## 3. Ruleset com Dupla Proteção para `aresta-climb/aresta_api` (PEAs e Contratos)

- **Ruleset Name**: `Pull Request Merging Rules`
- **Target**: branch padrão (`main`)
- **Bypass list**:
  - `OrganizationAdmin` (`always`)
  - `aresta-climb-bot` (`Integration: 3572763`, `always`)
- **Branch rules**:
  - [x] `Restrict deletions` e `Block force pushes`
  - [x] `Require a pull request before merging`:
    - `required_approving_review_count: 1`
    - `dismiss_stale_reviews_on_push: true`
    - `require_code_owner_review: true` (combinado com `.github/CODEOWNERS` focado em `/peas/ @RenatoUtsch @eduardoutsch` e `caminhos_bloqueados: "peas/"` no `pr-approve.yml`: garante revisão cruzada humana para PEAs e libera `/approve` / `/aprovar` para `proto/`, `openapi/`, `sql/`, `skills/` e `src/`)
  - [x] `Require status checks to pass` (`strict_required_status_checks_policy: false`):
    - `DCO`
    - `Validar PEAs, Contratos, Ruff, Mypy e Pytest`

---

## 4. Ruleset para Repositórios de Código e `.github` (`aresta_app`, `aresta_backend`, `arestaclimb.com`, `fixalog`, `umami`, `.github`)

- **Ruleset Name**: `Pull Request Merging Rules`
- **Target**: branch padrão (`main` ou `master` no `umami`)
- **Bypass list**:
  - `OrganizationAdmin` (`always`)
  - `aresta-climb-bot` (`Integration: 3572763`, `always`)
- **Branch rules**:
  - [x] `Restrict deletions` e `Block force pushes`
  - [x] `Require a pull request before merging`:
    - `required_approving_review_count: 1`
    - `dismiss_stale_reviews_on_push: true`
  - [x] `Require status checks to pass` (`strict_required_status_checks_policy: false`):
    - `DCO`
    - `governanca / Verificar Declaração de Governança PEA`
    - Check principal de testes do respectivo `pr-code-validator.yml`

---

## 5. Ruleset para `aresta-climb/aresta_db` (Integrador Dedicado `pr-integrator.yml`)

- Mantém `pr-integrator.yml` (compilação automática de `generated/` via `deploy_generated.py` antes do merge) com verificação real de permissão via API e suporte a `/approve` e `/aprovar` em linha própria.
- **Branch rules**:
  - `dismiss_stale_reviews_on_push: true`
  - `strict_required_status_checks_policy: true` (pois o `pr-integrator.yml` ressincroniza com `origin/main` e assina com DCO antes do merge)
  - `aresta-climb-bot` (`Integration: 3572763`) em modo `exempt` no bypass.
