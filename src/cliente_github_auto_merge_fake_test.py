# SPDX-FileCopyrightText: Copyright (C) 2026 Aresta Climb Contributors
# SPDX-License-Identifier: MPL-2.0

"""
Testes comportamentais espelhados 1:1 para `src/cliente_github_auto_merge_fake.py`.
"""

from __future__ import annotations

import pytest

from src.auto_merge_pr import (
    ArquivoAlteradoPr,
    DetalhesPullRequest,
    ErroClienteGithubAutoMerge,
    ErroPrJaProntoParaMerge,
)
from src.cliente_github_auto_merge_fake import ClienteGithubAutoMergeFake


def _criar_pr(numero: int = 10, merge_state: str = "BLOCKED") -> DetalhesPullRequest:
    return DetalhesPullRequest(
        numero=numero,
        node_id=f"PR_node_{numero}",
        estado="OPEN",
        rascunho=False,
        autor="RenatoUtsch",
        head_sha="abc1234567890",
        mergeable="MERGEABLE",
        merge_state_status=merge_state,
        auto_merge_ativo=False,
        revisores_aprovados=(),
    )


def test_fake_registra_e_retorna_estado_em_memoria() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(10, _criar_pr(10, "BLOCKED"), _criar_pr(10, "CLEAN"))
    fake.registrar_arquivos_pr(10, [ArquivoAlteradoPr("proto/v1.proto", None)])
    fake.registrar_comentarios_pr(10, [("RenatoUtsch", "/aprovar")])

    assert fake.obter_permissao_usuario("renatoutsch") == "admin"
    assert fake.obter_permissao_usuario("desconhecido") == "none"
    assert fake.obter_detalhes_pr(10).merge_state_status == "BLOCKED"
    assert fake.obter_detalhes_pr(10).merge_state_status == "CLEAN"
    assert fake.obter_detalhes_pr(10).merge_state_status == "CLEAN"
    assert fake.listar_arquivos_pr(10) == [ArquivoAlteradoPr("proto/v1.proto", None)]
    assert fake.listar_comentarios_pr(10) == [("RenatoUtsch", "/aprovar")]

    fake.submeter_revisao_aprovada(10, "abc1234567890", "ok")
    fake.ativar_auto_merge("PR_node_10", "abc1234567890", "merge")
    fake.desativar_auto_merge("PR_node_10")
    fake.realizar_merge_imediato(10, "abc1234567890", "squash")
    fake.comentar_pr(10, "comentário")
    fake.reagir_comentario(99, "rocket")

    assert fake.revisoes_submetidas == [(10, "abc1234567890", "ok")]
    assert fake.auto_merges_ativados == [("PR_node_10", "abc1234567890", "merge")]
    assert fake.auto_merges_desativados == ["PR_node_10"]
    assert fake.merges_imediatos == [(10, "abc1234567890", "squash")]
    assert fake.comentarios_publicados == [(10, "comentário")]
    assert fake.reacoes_registradas == [(99, "rocket")]


def test_fake_simula_erros_e_pr_inexistente() -> None:
    fake_vazio = ClienteGithubAutoMergeFake()
    with pytest.raises(ErroClienteGithubAutoMerge):
        fake_vazio.obter_detalhes_pr(999)

    fake_vazio.submeter_revisao_aprovada(999, "sha", "ok")
    assert fake_vazio.revisoes_submetidas == [(999, "sha", "ok")]

    fake_vazio.configurar_auto_merge_ja_pronto("PR_clean")
    with pytest.raises(ErroPrJaProntoParaMerge):
        fake_vazio.ativar_auto_merge("PR_clean", "sha", "merge")

    fake_vazio.configurar_erro_auto_merge("PR_err", "falha graphql")
    with pytest.raises(ErroClienteGithubAutoMerge, match="falha graphql"):
        fake_vazio.ativar_auto_merge("PR_err", "sha", "merge")

    fake_vazio.configurar_erro_desativar_auto_merge("PR_err", "falha desativar")
    with pytest.raises(ErroClienteGithubAutoMerge, match="falha desativar"):
        fake_vazio.desativar_auto_merge("PR_err")

    fake_vazio.configurar_erro_merge_imediato(10, "Pull Request is not mergeable")
    with pytest.raises(ErroClienteGithubAutoMerge, match="not mergeable"):
        fake_vazio.realizar_merge_imediato(10, "sha", "merge")

    fake_erro = ClienteGithubAutoMergeFake(erro_simulado="rede indisponivel")
    with pytest.raises(ErroClienteGithubAutoMerge, match="rede indisponivel"):
        fake_erro.obter_permissao_usuario("alguem")
    with pytest.raises(ErroClienteGithubAutoMerge, match="rede indisponivel"):
        fake_erro.obter_detalhes_pr(1)
    with pytest.raises(ErroClienteGithubAutoMerge, match="rede indisponivel"):
        fake_erro.listar_arquivos_pr(1)
    with pytest.raises(ErroClienteGithubAutoMerge, match="rede indisponivel"):
        fake_erro.submeter_revisao_aprovada(1, "sha", "ok")
    with pytest.raises(ErroClienteGithubAutoMerge, match="rede indisponivel"):
        fake_erro.ativar_auto_merge("id", "sha", "merge")
    with pytest.raises(ErroClienteGithubAutoMerge, match="rede indisponivel"):
        fake_erro.desativar_auto_merge("id")
    with pytest.raises(ErroClienteGithubAutoMerge, match="rede indisponivel"):
        fake_erro.realizar_merge_imediato(1, "sha", "merge")
    with pytest.raises(ErroClienteGithubAutoMerge, match="rede indisponivel"):
        fake_erro.comentar_pr(1, "oi")
    with pytest.raises(ErroClienteGithubAutoMerge, match="rede indisponivel"):
        fake_erro.reagir_comentario(1, "rocket")
    with pytest.raises(ErroClienteGithubAutoMerge, match="rede indisponivel"):
        fake_erro.listar_comentarios_pr(1)
