# Contribuindo com o Ecossistema Aresta Climb

Obrigado pelo interesse em colaborar com o **Aresta Climb**! Construímos guias interativos, ferramentas de campo e infraestrutura aberta para a comunidade de escalada.

👉 **Guia completo e interativo de contribuição:** **[https://arestaclimb.com/contribuir](https://arestaclimb.com/contribuir)**

---

## Resumo Rápido dos 3 Caminhos de Participação

| O que você quer fazer? | Por onde começar? |
|---|---|
| **Mapear picos, setores ou corrigir vias** | Baixe o **[Aresta Editor](https://arestaclimb.com/editor)** (Windows, macOS e Linux) e envie sugestões visualmente sem programar. |
| **Sugerir ideias ou propor funcionalidades novas** | Abra um tópico em **[GitHub Discussions](https://github.com/orgs/aresta-climb/discussions)** ou submeta uma **PEA (*Proposta de Evolução do Aresta*)** em [`aresta_api/peas/`](https://github.com/aresta-climb/aresta_api/tree/main/peas). |
| **Corrigir bugs, performance ou refatorar código** | Abra um **Pull Request** diretamente no repositório correspondente seguindo TDD, 100% de cobertura comportamental e commits assinados com DCO (`git commit -s`). |

---

## Regras Inegociáveis para Código e Arquitetura

1. **Sem Pushes Diretos na `main`**: toda alteração entra via Pull Request validado pelo CI.
2. **PEA Aprovada antes de Funcionalidades Novas**: nenhuma funcionalidade nova ou alteração de contrato compartilhado inicia especificação OpenSpec ou codificação sem uma `PEA-NNNN` integrada na branch `main` em `aresta_api/peas/`. Bugfixes, issues do Sentry, performance e refatorações internas seguem via rápida direta marcando *Dispensa PEA* no template do PR.
3. **Developer Certificate of Origin (DCO v1.1)**: assine todos os seus commits com `-s` (`git commit -s -m "..."`), atestando conformidade com a licença **MPL 2.0** (código) e **ODbL 1.0** (metadados abertos).
4. **Princípios de Engenharia (`AGENTS.md`)**: leia o arquivo `AGENTS.md` na raiz do repositório em que for atuar (tudo em português brasileiro, TDD *Red-Green-Refactor*, 100% de cobertura 1:1, zero mocks para código interno e proibição absoluta de dados simulados em produção).
