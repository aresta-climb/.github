## Resumo da Mudança

<!-- Descreva de forma clara e objetiva o que este Pull Request faz e por quê. -->

## Governança PMA

<!-- Marque EXATAMENTE UMA opção abaixo (veja https://arestaclimb.com/contribuir): -->
- [ ] **Funcionalidade nova / mudança de contrato** — PMA aprovada: `PMA-0000`
- [ ] **Dispensa PMA** — Bugfix, automação interna de CI/CD, otimização de performance ou refatoração interna sem mudança de produto

## Checklist de Qualidade

- [ ] Commits assinados com DCO (`git commit -s`)
- [ ] TDD com 100% de cobertura comportamental (`uv run pytest --cov=src --cov-fail-under=100`)
- [ ] `uv run ruff check .`, `uv run ruff format --check .` e `uv run mypy src` sem erros
