# SPDX-FileCopyrightText: Copyright (C) 2026 Aresta Climb Contributors
# SPDX-License-Identifier: MPL-2.0

"""
Automação centralizada de aprovação e GitHub Auto-Merge nativo via comandos
`/approve` e `/aprovar` para Pull Requests da organização `aresta-climb`.

Responsabilidades:
- Interpretar `/approve` e `/aprovar` exclusivamente em linha própria, com método
  opcional (`merge`, `squash` ou `rebase`, padrão `merge`).
- Validar a permissão efetiva do solicitante na API do GitHub (`admin` ou `write`).
- Bloquear a auto-aprovação quando qualquer arquivo alterado/renomeado tocar um
  prefixo sensível configurado (como `pmas/` em `aresta_api`).
- Submeter revisão `APPROVED` vinculada ao `head_sha` atual em nome do
  `aresta-climb-bot` e habilitar o Auto-Merge nativo (`expectedHeadOid`) ou
  executar merge imediato (`--match-head-commit`) quando o PR já estiver `CLEAN`.
- Tratar de forma explícita PRs em rascunho, com conflitos ou abertos pelo próprio
  `aresta-climb-bot`.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol, cast

MetodoMerge = Literal["merge", "squash", "rebase"]

_PADRAO_COMANDO_APROVACAO = re.compile(
    r"^\s*/(approve|aprovar)(?:\s+(merge|squash|rebase))?\s*$",
    re.IGNORECASE,
)

_ESTADOS_PRONTOS_PARA_MERGE_IMEDIATO = frozenset({"CLEAN", "UNSTABLE", "HAS_HOOKS"})

_QUERY_DETALHES_PR = """
query($owner: String!, $repo: String!, $number: Int!) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      id
      number
      state
      isDraft
      headRefOid
      mergeable
      mergeStateStatus
      autoMergeRequest {
        mergeMethod
      }
      author {
        __typename
        login
      }
      latestReviews(first: 50) {
        nodes {
          state
          author {
            __typename
            login
          }
        }
      }
    }
  }
}
"""

_MUTATION_ATIVAR_AUTO_MERGE = """
mutation(
  $pullRequestId: ID!,
  $mergeMethod: PullRequestMergeMethod!,
  $expectedHeadOid: GitObjectID!
) {
  enablePullRequestAutoMerge(
    input: {
      pullRequestId: $pullRequestId
      mergeMethod: $mergeMethod
      expectedHeadOid: $expectedHeadOid
    }
  ) {
    pullRequest {
      number
      autoMergeRequest {
        mergeMethod
      }
    }
  }
}
"""


_MUTATION_DESATIVAR_AUTO_MERGE = """
mutation($pullRequestId: ID!) {
  disablePullRequestAutoMerge(input: { pullRequestId: $pullRequestId }) {
    pullRequest {
      number
    }
  }
}
"""


class ErroClienteGithubAutoMerge(RuntimeError):
    """Exceção lançada quando uma operação obrigatória na API do GitHub falha."""


class ErroPrJaProntoParaMerge(ErroClienteGithubAutoMerge):
    """Indica que o PR já satisfaz todas as regras obrigatórias e exige merge imediato."""


@dataclass(frozen=True)
class ComandoAprovacao:
    """Comando `/approve` ou `/aprovar` reconhecido em linha própria."""

    comando: Literal["approve", "aprovar"]
    metodo: MetodoMerge


@dataclass(frozen=True)
class DetalhesPullRequest:
    """Snapshot do estado atual de uma Pull Request consultado no GitHub."""

    numero: int
    node_id: str
    estado: str
    rascunho: bool
    autor: str
    head_sha: str
    mergeable: str
    merge_state_status: str
    auto_merge_ativo: bool
    revisores_aprovados: tuple[str, ...]
    auto_merge_metodo: MetodoMerge | None = None


@dataclass(frozen=True)
class ArquivoAlteradoPr:
    """Arquivo tocado em um Pull Request, preservando o caminho anterior em renames."""

    caminho: str
    caminho_anterior: str | None = None


@dataclass(frozen=True)
class ResultadoProcessamento:
    """Desfecho observável do processamento de comentário ou revisão."""

    status: str
    mensagem: str


class InterfaceClienteGithubAutoMerge(Protocol):
    """Contrato compartilhado entre `ClienteGithubAutoMerge` e `ClienteGithubAutoMergeFake`."""

    def obter_permissao_usuario(self, usuario: str) -> str: ...

    def obter_detalhes_pr(self, numero_pr: int) -> DetalhesPullRequest: ...

    def listar_arquivos_pr(self, numero_pr: int) -> list[ArquivoAlteradoPr]: ...

    def submeter_revisao_aprovada(
        self,
        numero_pr: int,
        head_sha: str,
        corpo: str,
    ) -> None: ...

    def ativar_auto_merge(
        self,
        node_id_pr: str,
        head_sha: str,
        metodo: MetodoMerge,
    ) -> None: ...

    def desativar_auto_merge(self, node_id_pr: str) -> None: ...

    def realizar_merge_imediato(
        self,
        numero_pr: int,
        head_sha: str,
        metodo: MetodoMerge,
    ) -> None: ...

    def comentar_pr(self, numero_pr: int, corpo: str) -> None: ...

    def reagir_comentario(self, id_comentario: int, reacao: str) -> None: ...

    def listar_comentarios_pr(self, numero_pr: int) -> list[tuple[str, str]]: ...


def _executar_gh_padrao(cmd: list[str]) -> subprocess.CompletedProcess[str]:  # pragma: no cover
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def _normalizar_login_ator(ator: dict[str, object] | None) -> str:
    """Normaliza logins GraphQL garantindo o sufixo `[bot]` para contas do tipo `Bot`."""
    if not ator:
        return ""
    login = str(ator.get("login", ""))
    tipo = str(ator.get("__typename", ""))
    if tipo == "Bot" and login and not login.endswith("[bot]"):
        return f"{login}[bot]"
    return login


def _login_bot(app_slug: str) -> str:
    """Retorna o login canônico `<slug>[bot]` do GitHub App."""
    return app_slug if app_slug.endswith("[bot]") else f"{app_slug}[bot]"


class ClienteGithubAutoMerge:
    """Implementação real que interage com as APIs REST e GraphQL via `gh` CLI."""

    def __init__(
        self,
        repositorio: str,
        executor_comando: Callable[
            [list[str]], subprocess.CompletedProcess[str]
        ] = _executar_gh_padrao,
    ) -> None:
        partes = repositorio.split("/")
        if len(partes) != 2 or not partes[0] or not partes[1]:
            raise ValueError(f"Repositório deve estar no formato 'owner/repo': {repositorio!r}")
        self._repositorio = repositorio
        self._owner = partes[0]
        self._nome_repo = partes[1]
        self._executor = executor_comando

    def obter_permissao_usuario(self, usuario: str) -> str:
        """Consulta a permissão efetiva (`admin`, `write`, `read`, `none`) na API REST."""
        res = self._executor(
            ["gh", "api", f"repos/{self._repositorio}/collaborators/{usuario}/permission"]
        )
        if res.returncode != 0:
            if "404" in res.stderr:
                return "none"
            raise ErroClienteGithubAutoMerge(
                f"Falha ao consultar permissão de @{usuario}: {res.stderr.strip()}"
            )
        dados = json.loads(res.stdout)
        return str(dados.get("permission", "none"))

    def obter_detalhes_pr(self, numero_pr: int) -> DetalhesPullRequest:
        """Obtém metadados completos do Pull Request em uma única chamada GraphQL."""
        res = self._executor(
            [
                "gh",
                "api",
                "graphql",
                "-f",
                f"query={_QUERY_DETALHES_PR}",
                "-f",
                f"owner={self._owner}",
                "-f",
                f"repo={self._nome_repo}",
                "-F",
                f"number={numero_pr}",
            ]
        )
        if res.returncode != 0:
            raise ErroClienteGithubAutoMerge(
                f"Falha ao consultar detalhes do PR #{numero_pr}: {res.stderr.strip()}"
            )
        payload = json.loads(res.stdout)
        pr = payload["data"]["repository"]["pullRequest"]
        if pr is None:
            raise ErroClienteGithubAutoMerge(
                f"PR #{numero_pr} não encontrado em {self._repositorio}."
            )

        revisores: list[str] = []
        for no in pr["latestReviews"]["nodes"]:
            if no.get("state") == "APPROVED":
                login = _normalizar_login_ator(no.get("author"))
                if login:
                    revisores.append(login)

        auto_merge_req = pr.get("autoMergeRequest")
        auto_merge_metodo: MetodoMerge | None = (
            cast(MetodoMerge, str(auto_merge_req["mergeMethod"]).lower())
            if auto_merge_req is not None
            else None
        )

        return DetalhesPullRequest(
            numero=int(pr["number"]),
            node_id=str(pr["id"]),
            estado=str(pr["state"]),
            rascunho=bool(pr["isDraft"]),
            autor=_normalizar_login_ator(pr.get("author")),
            head_sha=str(pr["headRefOid"]),
            mergeable=str(pr["mergeable"]),
            merge_state_status=str(pr["mergeStateStatus"]),
            auto_merge_ativo=auto_merge_req is not None,
            revisores_aprovados=tuple(revisores),
            auto_merge_metodo=auto_merge_metodo,
        )

    def listar_arquivos_pr(self, numero_pr: int) -> list[ArquivoAlteradoPr]:
        """Lista todos os arquivos alterados no PR com paginação completa."""
        res = self._executor(
            [
                "gh",
                "api",
                "--paginate",
                "--slurp",
                f"repos/{self._repositorio}/pulls/{numero_pr}/files?per_page=100",
            ]
        )
        if res.returncode != 0:
            raise ErroClienteGithubAutoMerge(
                f"Falha ao listar arquivos do PR #{numero_pr}: {res.stderr.strip()}"
            )
        paginas = json.loads(res.stdout)
        return [
            ArquivoAlteradoPr(
                caminho=str(item["filename"]),
                caminho_anterior=(
                    str(item["previous_filename"]) if item.get("previous_filename") else None
                ),
            )
            for pagina in paginas
            for item in pagina
        ]

    def submeter_revisao_aprovada(
        self,
        numero_pr: int,
        head_sha: str,
        corpo: str,
    ) -> None:
        """Submete revisão `APPROVE` explicitamente amarrada ao `head_sha` atual."""
        res = self._executor(
            [
                "gh",
                "api",
                "-X",
                "POST",
                f"repos/{self._repositorio}/pulls/{numero_pr}/reviews",
                "-f",
                f"commit_id={head_sha}",
                "-f",
                "event=APPROVE",
                "-f",
                f"body={corpo}",
            ]
        )
        if res.returncode != 0:
            raise ErroClienteGithubAutoMerge(
                f"Falha ao aprovar PR #{numero_pr}: {res.stderr.strip()}"
            )

    def ativar_auto_merge(
        self,
        node_id_pr: str,
        head_sha: str,
        metodo: MetodoMerge,
    ) -> None:
        """Habilita o GitHub Auto-Merge nativo via GraphQL amarrado a `expectedHeadOid`."""
        res = self._executor(
            [
                "gh",
                "api",
                "graphql",
                "-f",
                f"query={_MUTATION_ATIVAR_AUTO_MERGE}",
                "-f",
                f"pullRequestId={node_id_pr}",
                "-f",
                f"mergeMethod={metodo.upper()}",
                "-f",
                f"expectedHeadOid={head_sha}",
            ]
        )
        if res.returncode != 0:
            saida_completa = f"{res.stdout}\n{res.stderr}"
            saida_minuscula = saida_completa.lower()
            if "clean status" in saida_minuscula or "unstable status" in saida_minuscula:
                raise ErroPrJaProntoParaMerge(saida_completa.strip())
            raise ErroClienteGithubAutoMerge(
                f"Falha ao ativar auto-merge ({node_id_pr}): {saida_completa.strip()}"
            )

    def desativar_auto_merge(self, node_id_pr: str) -> None:
        """Desabilita o GitHub Auto-Merge nativo via GraphQL antes de trocar o método."""
        res = self._executor(
            [
                "gh",
                "api",
                "graphql",
                "-f",
                f"query={_MUTATION_DESATIVAR_AUTO_MERGE}",
                "-f",
                f"pullRequestId={node_id_pr}",
            ]
        )
        if res.returncode != 0:
            saida_completa = f"{res.stdout}\n{res.stderr}"
            raise ErroClienteGithubAutoMerge(
                f"Falha ao desativar auto-merge ({node_id_pr}): {saida_completa.strip()}"
            )

    def realizar_merge_imediato(
        self,
        numero_pr: int,
        head_sha: str,
        metodo: MetodoMerge,
    ) -> None:
        """Realiza o merge imediato do PR garantindo que o HEAD ainda é `head_sha`."""
        res = self._executor(
            [
                "gh",
                "pr",
                "merge",
                str(numero_pr),
                "--repo",
                self._repositorio,
                f"--{metodo}",
                "--match-head-commit",
                head_sha,
            ]
        )
        if res.returncode != 0:
            raise ErroClienteGithubAutoMerge(
                f"Falha ao integrar PR #{numero_pr}: {res.stderr.strip()}"
            )

    def comentar_pr(self, numero_pr: int, corpo: str) -> None:
        """Publica um comentário no Pull Request."""
        res = self._executor(
            [
                "gh",
                "api",
                "-X",
                "POST",
                f"repos/{self._repositorio}/issues/{numero_pr}/comments",
                "-f",
                f"body={corpo}",
            ]
        )
        if res.returncode != 0:
            raise ErroClienteGithubAutoMerge(
                f"Falha ao comentar no PR #{numero_pr}: {res.stderr.strip()}"
            )

    def reagir_comentario(self, id_comentario: int, reacao: str) -> None:
        """Adiciona uma reação ao comentário disparador."""
        res = self._executor(
            [
                "gh",
                "api",
                "-X",
                "POST",
                f"repos/{self._repositorio}/issues/comments/{id_comentario}/reactions",
                "-f",
                f"content={reacao}",
            ]
        )
        if res.returncode != 0:
            raise ErroClienteGithubAutoMerge(
                f"Falha ao reagir ao comentário #{id_comentario}: {res.stderr.strip()}"
            )

    def listar_comentarios_pr(self, numero_pr: int) -> list[tuple[str, str]]:
        """Lista todos os comentários `(autor, corpo)` do PR com paginação completa."""
        res = self._executor(
            [
                "gh",
                "api",
                "--paginate",
                "--slurp",
                f"repos/{self._repositorio}/issues/{numero_pr}/comments?per_page=100",
            ]
        )
        if res.returncode != 0:
            raise ErroClienteGithubAutoMerge(
                f"Falha ao listar comentários do PR #{numero_pr}: {res.stderr.strip()}"
            )
        paginas = json.loads(res.stdout)
        return [
            (str(item["user"]["login"]), str(item.get("body", "")))
            for pagina in paginas
            for item in pagina
        ]


def extrair_comando_aprovacao(
    corpo_comentario: str,
    metodo_padrao: MetodoMerge = "merge",
) -> ComandoAprovacao | None:
    """Extrai o primeiro comando `/approve` ou `/aprovar` em linha própria do comentário."""
    for linha in corpo_comentario.splitlines():
        correspondencia = _PADRAO_COMANDO_APROVACAO.match(linha)
        if correspondencia:
            comando = cast(Literal["approve", "aprovar"], correspondencia.group(1).lower())
            metodo_bruto = correspondencia.group(2)
            metodo = cast(MetodoMerge, metodo_bruto.lower()) if metodo_bruto else metodo_padrao
            return ComandoAprovacao(comando=comando, metodo=metodo)
    return None


def usuario_tem_permissao_escrita(permissao: str) -> bool:
    """Retorna True somente quando a permissão efetiva da API é `admin` ou `write`."""
    return permissao.strip().lower() in {"admin", "write"}


def _normalizar_caminho(caminho: str) -> str:
    normalizado = caminho.strip().replace("\\", "/")
    while normalizado.startswith("./"):
        normalizado = normalizado[2:]
    return normalizado.lstrip("/")


def _corresponde_prefixo(caminho: str, prefixo: str) -> bool:
    caminho_norm = _normalizar_caminho(caminho)
    prefixo_sem_barra = _normalizar_caminho(prefixo).rstrip("/")
    return caminho_norm == prefixo_sem_barra or caminho_norm.startswith(f"{prefixo_sem_barra}/")


def encontrar_arquivos_bloqueados(
    arquivos: list[ArquivoAlteradoPr],
    prefixos_bloqueados: list[str],
) -> list[str]:
    """Retorna os caminhos (atuais ou anteriores em rename) que violam os prefixos bloqueados."""
    prefixos_validos = [p for p in prefixos_bloqueados if _normalizar_caminho(p).rstrip("/")]
    encontrados: set[str] = set()
    for arquivo in arquivos:
        candidatos = [arquivo.caminho]
        if arquivo.caminho_anterior:
            candidatos.append(arquivo.caminho_anterior)
        for candidato in candidatos:
            if any(_corresponde_prefixo(candidato, prefixo) for prefixo in prefixos_validos):
                encontrados.add(_normalizar_caminho(candidato))
    return sorted(encontrados)


def _reagir_se_possivel(
    cliente: InterfaceClienteGithubAutoMerge,
    id_comentario: int,
    reacao: str,
) -> None:
    if id_comentario > 0:
        cliente.reagir_comentario(id_comentario, reacao)


def _resultado_pr_ja_integrado(
    *,
    pr_atual: DetalhesPullRequest,
    head_sha_esperado: str,
    autor_solicitante: str,
    cliente: InterfaceClienteGithubAutoMerge,
    id_comentario: int,
) -> ResultadoProcessamento:
    """Finaliza sem erro quando o PR já foi integrado durante o fluxo no mesmo commit."""
    if pr_atual.head_sha != head_sha_esperado:
        return ResultadoProcessamento(
            "ignorado",
            f"PR #{pr_atual.numero} já foi integrado em outro commit ({pr_atual.head_sha[:7]}).",
        )
    sha_curto = head_sha_esperado[:7]
    _reagir_se_possivel(cliente, id_comentario, "rocket")
    cliente.comentar_pr(
        pr_atual.numero,
        f"Pull Request integrado automaticamente no commit `{sha_curto}` "
        f"após aprovação a pedido de @{autor_solicitante}.",
    )
    return ResultadoProcessamento(
        "merge_realizado",
        f"Pull Request integrado automaticamente no commit {sha_curto}.",
    )


def _reconciliar_se_mesclado_ou_relancar(
    *,
    numero_pr: int,
    head_sha_esperado: str,
    autor_solicitante: str,
    cliente: InterfaceClienteGithubAutoMerge,
    id_comentario: int,
    erro: ErroClienteGithubAutoMerge,
) -> ResultadoProcessamento:
    """Confirma sucesso só se a API provar `MERGED`; preserva Fail-Fast para falhas reais."""
    pr_atual = cliente.obter_detalhes_pr(numero_pr)
    if pr_atual.estado.upper() == "MERGED":
        return _resultado_pr_ja_integrado(
            pr_atual=pr_atual,
            head_sha_esperado=head_sha_esperado,
            autor_solicitante=autor_solicitante,
            cliente=cliente,
            id_comentario=id_comentario,
        )
    raise erro


def _integrar_ou_ativar_auto_merge(
    pr: DetalhesPullRequest,
    metodo: MetodoMerge,
    autor_solicitante: str,
    cliente: InterfaceClienteGithubAutoMerge,
    id_comentario: int,
) -> ResultadoProcessamento:
    """Executa merge imediato quando `CLEAN` ou habilita o Auto-Merge nativo amarrado ao SHA."""
    sha_curto = pr.head_sha[:7]
    if pr.auto_merge_ativo and pr.auto_merge_metodo == metodo:
        _reagir_se_possivel(cliente, id_comentario, "rocket")
        cliente.comentar_pr(
            pr.numero,
            f"Auto-merge nativo já ativo (`{metodo}`) para o commit `{sha_curto}` "
            f"após solicitação de @{autor_solicitante}.",
        )
        return ResultadoProcessamento(
            "auto_merge_ativado",
            f"Auto-merge ({metodo}) já estava ativo.",
        )

    merge_imediato = False
    try:
        if pr.auto_merge_ativo:
            cliente.desativar_auto_merge(pr.node_id)

        if pr.merge_state_status.upper() in _ESTADOS_PRONTOS_PARA_MERGE_IMEDIATO:
            cliente.realizar_merge_imediato(pr.numero, pr.head_sha, metodo)
            merge_imediato = True
        else:
            try:
                cliente.ativar_auto_merge(pr.node_id, pr.head_sha, metodo)
            except ErroPrJaProntoParaMerge:
                cliente.realizar_merge_imediato(pr.numero, pr.head_sha, metodo)
                merge_imediato = True
    except ErroClienteGithubAutoMerge as erro:
        return _reconciliar_se_mesclado_ou_relancar(
            numero_pr=pr.numero,
            head_sha_esperado=pr.head_sha,
            autor_solicitante=autor_solicitante,
            cliente=cliente,
            id_comentario=id_comentario,
            erro=erro,
        )

    _reagir_se_possivel(cliente, id_comentario, "rocket")
    if merge_imediato:
        cliente.comentar_pr(
            pr.numero,
            f"Merge realizado imediatamente (`{metodo}`) no commit `{sha_curto}` "
            f"a pedido de @{autor_solicitante}.",
        )
        return ResultadoProcessamento("merge_realizado", f"Merge imediato ({metodo}) concluído.")

    cliente.comentar_pr(
        pr.numero,
        f"Auto-merge nativo ativado (`{metodo}`) para o commit `{sha_curto}` "
        f"a pedido de @{autor_solicitante}. O Pull Request será integrado automaticamente "
        "assim que todas as checagens obrigatórias forem concluídas.",
    )
    return ResultadoProcessamento("auto_merge_ativado", f"Auto-merge ({metodo}) ativado.")


def _validar_caminhos_bloqueados(
    numero_pr: int,
    prefixos_bloqueados: list[str],
    cliente: InterfaceClienteGithubAutoMerge,
    id_comentario: int,
) -> ResultadoProcessamento | None:
    if not prefixos_bloqueados:
        return None
    arquivos = cliente.listar_arquivos_pr(numero_pr)
    bloqueados = encontrar_arquivos_bloqueados(arquivos, prefixos_bloqueados)
    if not bloqueados:
        return None

    _reagir_se_possivel(cliente, id_comentario, "confused")
    lista_md = "\n".join(f"- `{caminho}`" for caminho in bloqueados)
    cliente.comentar_pr(
        numero_pr,
        "Não é permitido usar `/approve` ou `/aprovar` neste Pull Request porque ele "
        "altera caminhos protegidos que exigem revisão cruzada humana:\n"
        f"{lista_md}\n\n"
        "Solicite a revisão de outro mantenedor pela interface do GitHub.",
    )
    return ResultadoProcessamento(
        "recusado_caminho_bloqueado",
        f"Caminhos bloqueados detectados: {', '.join(bloqueados)}",
    )


def processar_comentario_aprovacao(
    *,
    numero_pr: int,
    corpo_comentario: str,
    autor_comentario: str,
    id_comentario: int,
    app_slug: str,
    cliente: InterfaceClienteGithubAutoMerge,
    prefixos_bloqueados: list[str] | None = None,
    metodo_padrao: MetodoMerge = "merge",
) -> ResultadoProcessamento:
    """Processa um comentário em Pull Request validando comando, permissão e regras de segurança."""
    comando = extrair_comando_aprovacao(corpo_comentario, metodo_padrao=metodo_padrao)
    if comando is None:
        return ResultadoProcessamento(
            "ignorado", "Comentário não contém comando `/approve` ou `/aprovar` em linha própria."
        )

    permissao = cliente.obter_permissao_usuario(autor_comentario)
    if not usuario_tem_permissao_escrita(permissao):
        _reagir_se_possivel(cliente, id_comentario, "confused")
        cliente.comentar_pr(
            numero_pr,
            f"@{autor_comentario}, apenas mantenedores com permissão de escrita (`write` ou "
            "`admin`) neste repositório podem usar `/approve` ou `/aprovar`.",
        )
        return ResultadoProcessamento(
            "recusado_permissao", f"Permissão insuficiente para @{autor_comentario}: {permissao}."
        )

    pr = cliente.obter_detalhes_pr(numero_pr)
    estado_pr = pr.estado.upper()
    if estado_pr != "OPEN":
        _reagir_se_possivel(cliente, id_comentario, "confused")
        if estado_pr == "MERGED":
            mensagem_pr = (
                f"@{autor_comentario}, este Pull Request já foi integrado (`MERGED`). "
                "Nenhuma ação foi executada."
            )
        else:
            mensagem_pr = (
                f"@{autor_comentario}, este Pull Request já está fechado (`{estado_pr}`) e não "
                "pode ser aprovado ou integrado por `/approve` ou `/aprovar`. Reabra o Pull "
                "Request (ou abra um novo apontando para a branch base correta) antes de tentar "
                "novamente."
            )
        cliente.comentar_pr(numero_pr, mensagem_pr)
        return ResultadoProcessamento("ignorado", f"PR #{numero_pr} está em estado {pr.estado}.")

    if pr.rascunho:
        _reagir_se_possivel(cliente, id_comentario, "confused")
        cliente.comentar_pr(
            numero_pr,
            "Este Pull Request ainda está em modo Rascunho (Draft). "
            "Marque como pronto para revisão (*Ready for review*) antes de usar "
            "`/approve` ou `/aprovar`.",
        )
        return ResultadoProcessamento("recusado_rascunho", "Pull Request em modo rascunho.")

    bloqueio = _validar_caminhos_bloqueados(
        numero_pr, prefixos_bloqueados or [], cliente, id_comentario
    )
    if bloqueio is not None:
        return bloqueio

    if pr.mergeable.upper() == "CONFLICTING":
        _reagir_se_possivel(cliente, id_comentario, "confused")
        cliente.comentar_pr(
            numero_pr,
            "Este Pull Request possui conflitos de merge. Resolva os conflitos antes de "
            "usar `/approve` ou `/aprovar`.",
        )
        return ResultadoProcessamento("recusado_conflito", "Pull Request com conflitos.")

    bot_login = _login_bot(app_slug)
    if pr.autor.lower() == bot_login.lower():
        aprovado_por_humano = any(
            revisor.lower() != bot_login.lower() for revisor in pr.revisores_aprovados
        )
        if not aprovado_por_humano:
            _reagir_se_possivel(cliente, id_comentario, "eyes")
            cliente.comentar_pr(
                numero_pr,
                f"Como este Pull Request foi aberto por `{bot_login}`, o GitHub impede que o "
                "bot aprove o próprio PR. Clique em **Review → Approve** na interface do GitHub "
                "e o auto-merge será ativado automaticamente.",
            )
            return ResultadoProcessamento(
                "aguardando_aprovacao_humana",
                "PR do próprio bot aguarda revisão humana na interface.",
            )
    else:
        head_sha_aprovado = pr.head_sha
        if pr.auto_merge_ativo and pr.auto_merge_metodo != comando.metodo:
            try:
                cliente.desativar_auto_merge(pr.node_id)
            except ErroClienteGithubAutoMerge as erro:
                return _reconciliar_se_mesclado_ou_relancar(
                    numero_pr=numero_pr,
                    head_sha_esperado=head_sha_aprovado,
                    autor_solicitante=autor_comentario,
                    cliente=cliente,
                    id_comentario=id_comentario,
                    erro=erro,
                )

        cliente.submeter_revisao_aprovada(
            numero_pr,
            head_sha_aprovado,
            f"Aprovado via `/{comando.comando}` por @{autor_comentario}.",
        )
        pr = cliente.obter_detalhes_pr(numero_pr)
        if pr.estado.upper() == "MERGED":
            return _resultado_pr_ja_integrado(
                pr_atual=pr,
                head_sha_esperado=head_sha_aprovado,
                autor_solicitante=autor_comentario,
                cliente=cliente,
                id_comentario=id_comentario,
            )
        if pr.estado.upper() != "OPEN":
            return ResultadoProcessamento(
                "ignorado", f"PR #{numero_pr} mudou para o estado {pr.estado} após a aprovação."
            )
        if pr.head_sha != head_sha_aprovado:
            _reagir_se_possivel(cliente, id_comentario, "confused")
            cliente.comentar_pr(
                numero_pr,
                f"Um novo commit (`{pr.head_sha[:7]}`) foi enviado durante a aprovação de "
                f"`{head_sha_aprovado[:7]}`. Revise o novo commit e envie `/approve` ou `/aprovar` "
                "novamente.",
            )
            return ResultadoProcessamento(
                "recusado_head_alterado",
                f"HEAD alterado de {head_sha_aprovado[:7]} para {pr.head_sha[:7]} após aprovação.",
            )

    return _integrar_ou_ativar_auto_merge(
        pr=pr,
        metodo=comando.metodo,
        autor_solicitante=autor_comentario,
        cliente=cliente,
        id_comentario=id_comentario,
    )


def processar_revisao_aprovada(
    *,
    numero_pr: int,
    autor_revisao: str,
    app_slug: str,
    cliente: InterfaceClienteGithubAutoMerge,
    prefixos_bloqueados: list[str] | None = None,
    metodo_padrao: MetodoMerge = "merge",
) -> ResultadoProcessamento:
    """Ativa auto-merge após aprovação humana em PR aberto pelo próprio bot que já teve comando."""
    bot_login = _login_bot(app_slug)
    if autor_revisao.lower() == bot_login.lower():
        return ResultadoProcessamento("ignorado", "Revisão submetida pelo próprio bot.")

    if not usuario_tem_permissao_escrita(cliente.obter_permissao_usuario(autor_revisao)):
        return ResultadoProcessamento("ignorado", "Revisor sem permissão de escrita.")

    pr = cliente.obter_detalhes_pr(numero_pr)
    if pr.autor.lower() != bot_login.lower():
        return ResultadoProcessamento("ignorado", "PR não foi aberto pelo bot integrador.")

    if pr.estado.upper() != "OPEN" or pr.rascunho:
        return ResultadoProcessamento("ignorado", "PR fechado ou em rascunho.")

    comando_encontrado: ComandoAprovacao | None = None
    solicitante = autor_revisao
    for autor_coment, corpo_coment in reversed(cliente.listar_comentarios_pr(numero_pr)):
        cmd = extrair_comando_aprovacao(corpo_coment, metodo_padrao=metodo_padrao)
        if cmd is not None and usuario_tem_permissao_escrita(
            cliente.obter_permissao_usuario(autor_coment)
        ):
            comando_encontrado = cmd
            solicitante = autor_coment
            break

    if comando_encontrado is None:
        return ResultadoProcessamento(
            "ignorado", "Nenhum comando `/approve` ou `/aprovar` prévio autorizado."
        )

    bloqueio = _validar_caminhos_bloqueados(numero_pr, prefixos_bloqueados or [], cliente, 0)
    if bloqueio is not None:
        return bloqueio

    if pr.mergeable.upper() == "CONFLICTING":
        return ResultadoProcessamento("recusado_conflito", "Pull Request com conflitos.")

    return _integrar_ou_ativar_auto_merge(
        pr=pr,
        metodo=comando_encontrado.metodo,
        autor_solicitante=solicitante,
        cliente=cliente,
        id_comentario=0,
    )


def _quebrar_prefixos(texto_bruto: str) -> list[str]:
    return [linha.strip() for linha in texto_bruto.splitlines() if linha.strip()]


def executar_cli(
    argv: list[str] | None = None,
    *,
    cliente: InterfaceClienteGithubAutoMerge | None = None,
) -> int:
    """Ponto de entrada CLI usado pelo workflow reutilizável `auto-merge-approve.yml`."""
    for stream in (sys.stdout, sys.stderr):
        getattr(stream, "reconfigure", lambda **_kw: None)(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Automação de /approve e /aprovar com GitHub Auto-Merge nativo."
    )
    subparsers = parser.add_subparsers(dest="subcomando", required=True)

    p_com = subparsers.add_parser("processar-comentario")
    p_com.add_argument("--repo", required=True)
    p_com.add_argument("--pr", type=int, required=True)
    p_com.add_argument("--autor", required=True)
    p_com.add_argument("--comentario-id", type=int, default=0)
    p_com.add_argument("--corpo", required=True)
    p_com.add_argument("--app-slug", required=True)
    p_com.add_argument("--caminhos-bloqueados", default="")
    p_com.add_argument("--metodo-padrao", choices=("merge", "squash", "rebase"), default="merge")

    p_rev = subparsers.add_parser("processar-revisao")
    p_rev.add_argument("--repo", required=True)
    p_rev.add_argument("--pr", type=int, required=True)
    p_rev.add_argument("--autor-revisao", required=True)
    p_rev.add_argument("--app-slug", required=True)
    p_rev.add_argument("--caminhos-bloqueados", default="")
    p_rev.add_argument("--metodo-padrao", choices=("merge", "squash", "rebase"), default="merge")

    args = parser.parse_args(argv)
    inst_cliente = cliente or ClienteGithubAutoMerge(args.repo)  # pragma: no cover
    prefixos = _quebrar_prefixos(args.caminhos_bloqueados)

    if args.subcomando == "processar-comentario":
        resultado = processar_comentario_aprovacao(
            numero_pr=args.pr,
            corpo_comentario=args.corpo,
            autor_comentario=args.autor,
            id_comentario=args.comentario_id,
            app_slug=args.app_slug,
            cliente=inst_cliente,
            prefixos_bloqueados=prefixos,
            metodo_padrao=args.metodo_padrao,
        )
    else:
        resultado = processar_revisao_aprovada(
            numero_pr=args.pr,
            autor_revisao=args.autor_revisao,
            app_slug=args.app_slug,
            cliente=inst_cliente,
            prefixos_bloqueados=prefixos,
            metodo_padrao=args.metodo_padrao,
        )

    print(f"[{resultado.status}] {resultado.mensagem}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(executar_cli())
