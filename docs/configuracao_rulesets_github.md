# Configuração dos GitHub Rulesets da Organização (`aresta-climb`)

Este guia documenta a configuração exata dos **Repository Rulesets** na branch `main` para implementar o fluxo orientado a Pull Requests da **PEA-0001** (Opção B): bloqueando `git push` direto na `main` para humanos, exigindo aprovação cruzada em PEAs/contratos e mantendo agilidade para quem possui permissão de escrita nos repositórios de código.

---

## 1. Ruleset Estrito para `aresta-climb/aresta_api` (PEAs e Contratos)

Acesse `https://github.com/aresta-climb/aresta_api/settings/rules` → **New ruleset → New branch ruleset**:

- **Ruleset Name**: `protecao-main-peas-e-contratos`
- **Enforcement status**: `Active`
- **Bypass list**:
  - Adicione o GitHub App **`aresta-climb-bot`** (e `github-actions` se utilizado em `generate_protobuf.yml`) com modo **`Always allow`** (permite commits automáticos de bindings gerados sem quebrar o CI).
  - *Opcional para emergências*: `Repository admin` apenas se desejar escape manual explícito, mantendo revisões normais sempre ativas.
- **Target branches**: `Include default branch` (`main`)
- **Branch rules**:
  - [x] `Restrict deletions`
  - [x] `Block force pushes`
  - [x] `Require a pull request before merging`:
    - `Required approvals`: **`1`**
    - [x] `Require review from Code Owners` (aciona `.github/CODEOWNERS` exigindo aprovação de `@RenatoUtsch` ou `@eduardoutsch`; como o autor não pode aprovar o próprio PR, garante revisão cruzada entre os mantenedores e exige 1 aprovação para autores externos)
  - [x] `Require status checks to pass`:
    - Adicione o check `Validar PEAs, Contratos, Ruff, Mypy e Pytest`

---

## 2. Ruleset Ágil para Repositórios de Código (`aresta_app`, `aresta_db`, `aresta_backend`, `arestaclimb.com`, `fixalog`)

Em cada repositório (`Settings → Rules → Rulesets → New branch ruleset`):

- **Ruleset Name**: `protecao-main-pr-obrigatorio`
- **Enforcement status**: `Active`
- **Bypass list**:
  1. Adicione **`aresta-climb-bot`** com modo **`Always allow`** (para workflows automatizados de release e atualização de termos legais).
  2. Adicione **`Role: Write`** e **`Repository admin`** com modo **`For pull requests only`**:
     - **Efeito exato**: bloqueia `git push` direto na `main` para todos (obrigando abrir PR e passar no `pr-code-validator`), mas permite que mantenedores com permissão de push façam merge de seus PRs de bugfix ou de funcionalidades já amparadas por PEA aprovada sem travar aguardando revisão humana adicional, enquanto PRs de Forks externos permanecem bloqueados até receberem `1` aprovação de mantenedor.
- **Target branches**: `Include default branch` (`main`)
- **Branch rules**:
  - [x] `Restrict deletions`
  - [x] `Block force pushes`
  - [x] `Require a pull request before merging`:
    - `Required approvals`: **`1`**
  - [x] `Require status checks to pass`:
    - Adicione `Verificar Declaração de Governança PEA` e os jobs de teste do respectivo `pr-code-validator.yml`.
