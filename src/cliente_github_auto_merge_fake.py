# SPDX-FileCopyrightText: Copyright (C) 2026 Aresta Climb Contributors
# SPDX-License-Identifier: MPL-2.0

"""
Biblioteca test-only de Fake determinístico em memória para `InterfaceClienteGithubAutoMerge`.
"""

from __future__ import annotations

from dataclasses import replace

from src.auto_merge_pr import (
    ArquivoAlteradoPr,
    DetalhesPullRequest,
    ErroClienteGithubAutoMerge,
    ErroPrJaProntoParaMerge,
    MetodoMerge,
)


class ClienteGithubAutoMergeFake:
    """Fake determinístico em memória que cumpre integralmente `InterfaceClienteGithubAutoMerge`."""

    def __init__(self, erro_simulado: str | None = None) -> None:
        self._erro_simulado = erro_simulado
        self._permissoes: dict[str, str] = {}
        self._detalhes_pr: dict[int, list[DetalhesPullRequest]] = {}
        self._arquivos_pr: dict[int, list[ArquivoAlteradoPr]] = {}
        self._comentarios_pr: dict[int, list[tuple[str, str]]] = {}
        self._erro_auto_merge_clean: set[str] = set()
        self._erro_auto_merge_generico: dict[str, str] = {}
        self._erro_desativar_auto_merge: dict[str, str] = {}
        self._erro_merge_imediato: dict[int, str] = {}
        self.revisoes_submetidas: list[tuple[int, str, str]] = []
        self.auto_merges_ativados: list[tuple[str, str, MetodoMerge]] = []
        self.auto_merges_desativados: list[str] = []
        self.merges_imediatos: list[tuple[int, str, MetodoMerge]] = []
        self.comentarios_publicados: list[tuple[int, str]] = []
        self.reacoes_registradas: list[tuple[int, str]] = []

    def registrar_permissao(self, usuario: str, permissao: str) -> None:
        """Define a permissão efetiva retornada para `usuario`."""
        self._permissoes[usuario.lower()] = permissao

    def registrar_detalhes_pr(
        self,
        numero_pr: int,
        *sequencia: DetalhesPullRequest,
    ) -> None:
        """Registra um ou mais snapshots sequenciais de `DetalhesPullRequest`."""
        self._detalhes_pr[numero_pr] = list(sequencia)

    def registrar_arquivos_pr(
        self,
        numero_pr: int,
        arquivos: list[ArquivoAlteradoPr],
    ) -> None:
        """Registra a lista de arquivos alterados de um Pull Request."""
        self._arquivos_pr[numero_pr] = list(arquivos)

    def registrar_comentarios_pr(
        self,
        numero_pr: int,
        comentarios: list[tuple[str, str]],
    ) -> None:
        """Registra os comentários existentes `(autor, corpo)` de um Pull Request."""
        self._comentarios_pr[numero_pr] = list(comentarios)

    def configurar_auto_merge_ja_pronto(self, node_id_pr: str) -> None:
        """Simula resposta GraphQL indicando que o PR já está em estado `CLEAN`."""
        self._erro_auto_merge_clean.add(node_id_pr)

    def configurar_erro_auto_merge(self, node_id_pr: str, mensagem: str) -> None:
        """Simula falha determinística ao ativar auto-merge para `node_id_pr`."""
        self._erro_auto_merge_generico[node_id_pr] = mensagem

    def configurar_erro_desativar_auto_merge(self, node_id_pr: str, mensagem: str) -> None:
        """Simula falha determinística ao desativar auto-merge para `node_id_pr`."""
        self._erro_desativar_auto_merge[node_id_pr] = mensagem

    def configurar_erro_merge_imediato(self, numero_pr: int, mensagem: str) -> None:
        """Simula falha determinística ao realizar merge imediato para `numero_pr`."""
        self._erro_merge_imediato[numero_pr] = mensagem

    def obter_permissao_usuario(self, usuario: str) -> str:
        """Retorna a permissão registrada para `usuario` (padrão `none`)."""
        if self._erro_simulado:
            raise ErroClienteGithubAutoMerge(self._erro_simulado)
        return self._permissoes.get(usuario.lower(), "none")

    def obter_detalhes_pr(self, numero_pr: int) -> DetalhesPullRequest:
        """Retorna o próximo snapshot de `DetalhesPullRequest` mantendo o último."""
        if self._erro_simulado:
            raise ErroClienteGithubAutoMerge(self._erro_simulado)
        fila = self._detalhes_pr.get(numero_pr)
        if not fila:
            raise ErroClienteGithubAutoMerge(f"PR #{numero_pr} não encontrado no Fake.")
        if len(fila) > 1:
            return fila.pop(0)
        return fila[0]

    def listar_arquivos_pr(self, numero_pr: int) -> list[ArquivoAlteradoPr]:
        """Retorna os arquivos alterados registrados para `numero_pr`."""
        if self._erro_simulado:
            raise ErroClienteGithubAutoMerge(self._erro_simulado)
        return list(self._arquivos_pr.get(numero_pr, []))

    def submeter_revisao_aprovada(
        self,
        numero_pr: int,
        head_sha: str,
        corpo: str,
    ) -> None:
        """Registra a revisão `APPROVED` e atualiza o snapshot atual se houver fila única."""
        if self._erro_simulado:
            raise ErroClienteGithubAutoMerge(self._erro_simulado)
        self.revisoes_submetidas.append((numero_pr, head_sha, corpo))
        fila = self._detalhes_pr.get(numero_pr)
        if fila and len(fila) == 1:
            atual = fila[0]
            fila[0] = replace(atual)

    def ativar_auto_merge(
        self,
        node_id_pr: str,
        head_sha: str,
        metodo: MetodoMerge,
    ) -> None:
        """Registra ativação de auto-merge ou lança erro simulado configurado."""
        if self._erro_simulado:
            raise ErroClienteGithubAutoMerge(self._erro_simulado)
        if node_id_pr in self._erro_auto_merge_generico:
            raise ErroClienteGithubAutoMerge(self._erro_auto_merge_generico[node_id_pr])
        if node_id_pr in self._erro_auto_merge_clean:
            raise ErroPrJaProntoParaMerge("Pull request is in clean status")
        self.auto_merges_ativados.append((node_id_pr, head_sha, metodo))

    def desativar_auto_merge(self, node_id_pr: str) -> None:
        """Registra desativação de auto-merge ou lança erro simulado configurado."""
        if self._erro_simulado:
            raise ErroClienteGithubAutoMerge(self._erro_simulado)
        if node_id_pr in self._erro_desativar_auto_merge:
            raise ErroClienteGithubAutoMerge(self._erro_desativar_auto_merge[node_id_pr])
        self.auto_merges_desativados.append(node_id_pr)

    def realizar_merge_imediato(
        self,
        numero_pr: int,
        head_sha: str,
        metodo: MetodoMerge,
    ) -> None:
        """Registra solicitação de merge imediato amarrado ao `head_sha`."""
        if self._erro_simulado:
            raise ErroClienteGithubAutoMerge(self._erro_simulado)
        if numero_pr in self._erro_merge_imediato:
            raise ErroClienteGithubAutoMerge(self._erro_merge_imediato[numero_pr])
        self.merges_imediatos.append((numero_pr, head_sha, metodo))

    def comentar_pr(self, numero_pr: int, corpo: str) -> None:
        """Registra comentário publicado no PR."""
        if self._erro_simulado:
            raise ErroClienteGithubAutoMerge(self._erro_simulado)
        self.comentarios_publicados.append((numero_pr, corpo))

    def reagir_comentario(self, id_comentario: int, reacao: str) -> None:
        """Registra reação adicionada ao comentário."""
        if self._erro_simulado:
            raise ErroClienteGithubAutoMerge(self._erro_simulado)
        self.reacoes_registradas.append((id_comentario, reacao))

    def listar_comentarios_pr(self, numero_pr: int) -> list[tuple[str, str]]:
        """Retorna os comentários `(autor, corpo)` registrados para `numero_pr`."""
        if self._erro_simulado:
            raise ErroClienteGithubAutoMerge(self._erro_simulado)
        return list(self._comentarios_pr.get(numero_pr, []))
