# 🧗 Aresta Climb — Repositório Institucional (`.github`)

Este repositório armazena o perfil público da organização **[Aresta Climb](https://github.com/aresta-climb)** no GitHub, os workflows reutilizáveis compartilhados entre os repositórios do ecossistema e a documentação canônica de governança.

- 📄 **[`profile/README.md`](./profile/README.md):** Apresentação institucional exibida na página principal da organização [`github.com/aresta-climb`](https://github.com/aresta-climb).
- 🛡️ **[`.github/workflows/validar-governanca-pea.yml`](./.github/workflows/validar-governanca-pea.yml):** Workflow reutilizável de verificação da declaração de governança PEA em Pull Requests.
- 🚀 **[`.github/workflows/auto-merge-approve.yml`](./.github/workflows/auto-merge-approve.yml):** Workflow reutilizável que habilita GitHub Auto-Merge nativo via `/approve` ou `/aprovar` (suportando `merge`, `squash` e `rebase`), alimentado pelo módulo [`src/auto_merge_pr.py`](./src/auto_merge_pr.py) testado com 100% de cobertura.
- 📐 **[`docs/configuracao_rulesets_github.md`](./docs/configuracao_rulesets_github.md):** Documentação canônica de rulesets, `CODEOWNERS` e auto-merge da organização.
- 🌐 **Site Oficial:** [arestaclimb.com](https://arestaclimb.com)
- ✍️ **Aresta Editor:** [arestaclimb.com/editor](https://arestaclimb.com/editor)

---

## 🧪 Desenvolvimento e Testes Locais

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest --cov=src --cov-report=term-missing --cov-fail-under=100
```

---

## ⚖️ Licença

Distribuído sob a licença **Mozilla Public License 2.0 (MPL 2.0)**. Consulte o arquivo [`LICENSE`](./LICENSE) para obter o texto integral.
