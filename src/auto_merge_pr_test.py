# SPDX-FileCopyrightText: Copyright (C) 2026 Aresta Climb Contributors
# SPDX-License-Identifier: MPL-2.0

"""
Testes comportamentais (TDD) para `src/auto_merge_pr.py`.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from src.auto_merge_pr import (
    ArquivoAlteradoPr,
    ClienteGithubAutoMerge,
    ComandoAprovacao,
    DetalhesPullRequest,
    ErroClienteGithubAutoMerge,
    ErroPrJaProntoParaMerge,
    MetodoMerge,
    encontrar_arquivos_bloqueados,
    executar_cli,
    extrair_comando_aprovacao,
    processar_comentario_aprovacao,
    processar_revisao_aprovada,
    usuario_tem_permissao_escrita,
)
from src.cliente_github_auto_merge_fake import ClienteGithubAutoMergeFake


def _pr(
    *,
    numero: int = 42,
    estado: str = "OPEN",
    rascunho: bool = False,
    autor: str = "RenatoUtsch",
    head_sha: str = "1111222233334444",
    mergeable: str = "MERGEABLE",
    merge_state_status: str = "BLOCKED",
    auto_merge_ativo: bool = False,
    auto_merge_metodo: MetodoMerge | None = None,
    revisores_aprovados: tuple[str, ...] = (),
) -> DetalhesPullRequest:
    return DetalhesPullRequest(
        numero=numero,
        node_id=f"PR_kwDO_{numero}",
        estado=estado,
        rascunho=rascunho,
        autor=autor,
        head_sha=head_sha,
        mergeable=mergeable,
        merge_state_status=merge_state_status,
        auto_merge_ativo=auto_merge_ativo,
        revisores_aprovados=revisores_aprovados,
        auto_merge_metodo=auto_merge_metodo,
    )


def test_extrair_comando_aprovacao_aceita_approve_e_aprovar_em_linha_propria() -> None:
    assert extrair_comando_aprovacao("/approve") == ComandoAprovacao("approve", "merge")
    assert extrair_comando_aprovacao("/aprovar") == ComandoAprovacao("aprovar", "merge")
    assert extrair_comando_aprovacao("  /Aprovar   SQUASH  \n") == ComandoAprovacao(
        "aprovar", "squash"
    )
    assert extrair_comando_aprovacao("Comentário prévio\n/APPROVE rebase\nObrigado!") == (
        ComandoAprovacao("approve", "rebase")
    )
    assert extrair_comando_aprovacao("/aprovar merge", metodo_padrao="squash") == ComandoAprovacao(
        "aprovar", "merge"
    )


def test_extrair_comando_aprovacao_ignora_mencoes_em_frases_ou_metodo_invalido() -> None:
    assert extrair_comando_aprovacao("Não rode /approve ainda") is None
    assert extrair_comando_aprovacao("Podemos usar /aprovar depois que passar") is None
    assert extrair_comando_aprovacao("/approve metodo_desconhecido") is None
    assert extrair_comando_aprovacao("") is None


def test_usuario_tem_permissao_escrita_aceita_apenas_admin_e_write() -> None:
    assert usuario_tem_permissao_escrita("admin") is True
    assert usuario_tem_permissao_escrita("WRITE") is True
    assert usuario_tem_permissao_escrita("read") is False
    assert usuario_tem_permissao_escrita("none") is False


def test_encontrar_arquivos_bloqueados_detecta_prefixos_e_renames() -> None:
    arquivos = [
        ArquivoAlteradoPr("proto/clima.proto"),
        ArquivoAlteradoPr("peas/PEA-0019-nova.md"),
        ArquivoAlteradoPr("docs/antigo.md", caminho_anterior="peas/PEA-0002-movida.md"),
        ArquivoAlteradoPr("peas_outro/arquivo.md"),
        ArquivoAlteradoPr("peas"),
    ]
    encontrados = encontrar_arquivos_bloqueados(arquivos, ["", "  ", "/peas/", "./docs/outro"])
    assert encontrados == ["peas", "peas/PEA-0002-movida.md", "peas/PEA-0019-nova.md"]

    encontrados_sem_barra = encontrar_arquivos_bloqueados(
        [ArquivoAlteradoPr("peas/a.md"), ArquivoAlteradoPr("peas_extra/a.md")],
        ["peas"],
    )
    assert encontrados_sem_barra == ["peas/a.md"]


def test_comentario_sem_comando_valido_e_ignorado_sem_chamar_api() -> None:
    fake = ClienteGithubAutoMergeFake()
    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="Lembrete: não digitar /aprovar antes da revisão",
        autor_comentario="RenatoUtsch",
        id_comentario=100,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "ignorado"
    assert fake.revisoes_submetidas == []
    assert fake.comentarios_publicados == []


def test_usuario_sem_permissao_de_escrita_e_recusado() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("visitante", "read")
    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/aprovar",
        autor_comentario="visitante",
        id_comentario=101,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "recusado_permissao"
    assert fake.revisoes_submetidas == []
    assert fake.reacoes_registradas == [(101, "confused")]
    assert len(fake.comentarios_publicados) == 1
    assert "@visitante" in fake.comentarios_publicados[0][1]


def test_pr_ja_mergeado_comenta_aviso_e_ignora() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(42, _pr(estado="MERGED"))

    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/approve",
        autor_comentario="RenatoUtsch",
        id_comentario=102,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "ignorado"
    assert fake.revisoes_submetidas == []
    assert fake.reacoes_registradas == [(102, "confused")]
    assert len(fake.comentarios_publicados) == 1
    assert fake.comentarios_publicados[0][0] == 42
    assert "@RenatoUtsch" in fake.comentarios_publicados[0][1]
    assert "MERGED" in fake.comentarios_publicados[0][1]


def test_pr_fechado_sem_merge_comenta_aviso_e_ignora() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(153, _pr(numero=153, estado="CLOSED"))

    res = processar_comentario_aprovacao(
        numero_pr=153,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=1020,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "ignorado"
    assert fake.revisoes_submetidas == []
    assert fake.reacoes_registradas == [(1020, "confused")]
    assert len(fake.comentarios_publicados) == 1
    assert fake.comentarios_publicados[0][0] == 153
    assert "@RenatoUtsch" in fake.comentarios_publicados[0][1]
    assert "CLOSED" in fake.comentarios_publicados[0][1]


def test_pr_em_rascunho_e_recusado_com_aviso() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(42, _pr(rascunho=True))

    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=103,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "recusado_rascunho"
    assert fake.reacoes_registradas == [(103, "confused")]
    assert "Rascunho" in fake.comentarios_publicados[0][1]


def test_caminho_bloqueado_recusa_aprovacao_em_peas_do_aresta_api() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(42, _pr())
    fake.registrar_arquivos_pr(
        42,
        [ArquivoAlteradoPr("peas/PEA-0020-teste.md")],
    )

    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=104,
        app_slug="aresta-climb-bot",
        cliente=fake,
        prefixos_bloqueados=["peas/"],
    )
    assert res.status == "recusado_caminho_bloqueado"
    assert fake.revisoes_submetidas == []
    assert fake.auto_merges_ativados == []
    assert fake.reacoes_registradas == [(104, "confused")]
    assert "peas/PEA-0020-teste.md" in fake.comentarios_publicados[0][1]


def test_pr_com_conflito_de_merge_falha_explicitamente() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("eduardoutsch", "write")
    fake.registrar_detalhes_pr(42, _pr(mergeable="CONFLICTING"))

    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/approve",
        autor_comentario="eduardoutsch",
        id_comentario=105,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "recusado_conflito"
    assert fake.revisoes_submetidas == []
    assert fake.reacoes_registradas == [(105, "confused")]


def test_aprovar_com_checks_rodando_submete_revisao_e_ativa_auto_merge() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        42,
        _pr(autor="RenatoUtsch", merge_state_status="BLOCKED"),
        _pr(autor="RenatoUtsch", merge_state_status="BLOCKED"),
    )
    fake.registrar_arquivos_pr(42, [ArquivoAlteradoPr("proto/croqui.proto")])

    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/aprovar squash",
        autor_comentario="RenatoUtsch",
        id_comentario=106,
        app_slug="aresta-climb-bot",
        cliente=fake,
        prefixos_bloqueados=["peas/"],
    )
    assert res.status == "auto_merge_ativado"
    assert fake.revisoes_submetidas == [
        (42, "1111222233334444", "Aprovado via `/aprovar` por @RenatoUtsch.")
    ]
    assert fake.auto_merges_ativados == [("PR_kwDO_42", "1111222233334444", "squash")]
    assert fake.merges_imediatos == []
    assert fake.reacoes_registradas == [(106, "rocket")]
    assert "squash" in fake.comentarios_publicados[0][1]


def test_aprovar_com_pr_ja_clean_executa_merge_imediato_amarrado_ao_sha() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        42,
        _pr(autor="aresta-climb-triagem[bot]", merge_state_status="BLOCKED"),
        _pr(autor="aresta-climb-triagem[bot]", merge_state_status="CLEAN"),
    )

    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/approve",
        autor_comentario="RenatoUtsch",
        id_comentario=107,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "merge_realizado"
    assert len(fake.revisoes_submetidas) == 1
    assert fake.merges_imediatos == [(42, "1111222233334444", "merge")]
    assert fake.reacoes_registradas == [(107, "rocket")]


def test_aprovar_com_pr_unstable_executa_merge_imediato() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        13,
        _pr(numero=13, merge_state_status="BLOCKED"),
        _pr(numero=13, merge_state_status="UNSTABLE"),
    )

    res = processar_comentario_aprovacao(
        numero_pr=13,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=1070,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "merge_realizado"
    assert fake.merges_imediatos == [(13, "1111222233334444", "merge")]
    assert fake.auto_merges_ativados == []
    assert fake.reacoes_registradas == [(1070, "rocket")]


def test_corrida_em_que_pr_fica_clean_durante_enable_auto_merge_faz_merge_imediato() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        42,
        _pr(merge_state_status="BLOCKED"),
        _pr(merge_state_status="BLOCKED"),
    )
    fake.configurar_auto_merge_ja_pronto("PR_kwDO_42")

    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/aprovar rebase",
        autor_comentario="RenatoUtsch",
        id_comentario=0,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "merge_realizado"
    assert fake.merges_imediatos == [(42, "1111222233334444", "rebase")]
    assert fake.reacoes_registradas == []


def test_auto_merge_previo_mesmo_metodo_nao_compete_com_github_apos_aprovacao() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        88,
        _pr(
            numero=88,
            merge_state_status="BLOCKED",
            auto_merge_ativo=True,
            auto_merge_metodo="merge",
        ),
        _pr(
            numero=88,
            merge_state_status="CLEAN",
            auto_merge_ativo=True,
            auto_merge_metodo="merge",
        ),
    )

    res = processar_comentario_aprovacao(
        numero_pr=88,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=201,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "auto_merge_ativado"
    assert len(fake.revisoes_submetidas) == 1
    assert fake.auto_merges_desativados == []
    assert fake.auto_merges_ativados == []
    assert fake.merges_imediatos == []
    assert fake.reacoes_registradas == [(201, "rocket")]
    assert "já ativo" in fake.comentarios_publicados[0][1]


def test_pr_ja_integrado_logo_apos_aprovacao_conclui_sem_erro() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        88,
        _pr(
            numero=88,
            merge_state_status="BLOCKED",
            auto_merge_ativo=True,
            auto_merge_metodo="merge",
        ),
        _pr(
            numero=88,
            estado="MERGED",
            merge_state_status="DIRTY",
            auto_merge_ativo=True,
            auto_merge_metodo="merge",
        ),
    )

    res = processar_comentario_aprovacao(
        numero_pr=88,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=202,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "merge_realizado"
    assert fake.merges_imediatos == []
    assert fake.auto_merges_ativados == []
    assert fake.reacoes_registradas == [(202, "rocket")]
    assert "integrado automaticamente" in fake.comentarios_publicados[0][1]


def test_pr_integrado_em_outro_commit_ou_fechado_apos_aprovacao_e_ignorado() -> None:
    fake_outro_sha = ClienteGithubAutoMergeFake()
    fake_outro_sha.registrar_permissao("RenatoUtsch", "admin")
    fake_outro_sha.registrar_detalhes_pr(
        88,
        _pr(numero=88, head_sha="aaaa1111"),
        _pr(numero=88, estado="MERGED", head_sha="bbbb2222"),
    )
    res_outro_sha = processar_comentario_aprovacao(
        numero_pr=88,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=203,
        app_slug="aresta-climb-bot",
        cliente=fake_outro_sha,
    )
    assert res_outro_sha.status == "ignorado"
    assert fake_outro_sha.reacoes_registradas == []
    assert fake_outro_sha.comentarios_publicados == []

    fake_fechado = ClienteGithubAutoMergeFake()
    fake_fechado.registrar_permissao("RenatoUtsch", "admin")
    fake_fechado.registrar_detalhes_pr(
        88,
        _pr(numero=88),
        _pr(numero=88, estado="CLOSED"),
    )
    res_fechado = processar_comentario_aprovacao(
        numero_pr=88,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=204,
        app_slug="aresta-climb-bot",
        cliente=fake_fechado,
    )
    assert res_fechado.status == "ignorado"
    assert fake_fechado.merges_imediatos == []


def test_push_concorrente_durante_aprovacao_recusa_sem_ativar_auto_merge() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        88,
        _pr(numero=88, head_sha="1111aaaa"),
        _pr(numero=88, head_sha="2222bbbb", merge_state_status="BLOCKED"),
    )

    res = processar_comentario_aprovacao(
        numero_pr=88,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=205,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "recusado_head_alterado"
    assert fake.auto_merges_ativados == []
    assert fake.merges_imediatos == []
    assert fake.reacoes_registradas == [(205, "confused")]
    assert "2222bbb" in fake.comentarios_publicados[0][1]


def test_corrida_merge_imediato_falha_porque_pr_ja_foi_mesclado_reconcilia() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        88,
        _pr(numero=88, merge_state_status="BLOCKED"),
        _pr(numero=88, merge_state_status="CLEAN"),
        _pr(numero=88, estado="MERGED", merge_state_status="DIRTY"),
    )
    fake.configurar_erro_merge_imediato(
        88,
        "Falha ao integrar PR #88: GraphQL: Pull Request is not mergeable (mergePullRequest)",
    )

    res = processar_comentario_aprovacao(
        numero_pr=88,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=206,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "merge_realizado"
    assert fake.reacoes_registradas == [(206, "rocket")]
    assert "integrado automaticamente" in fake.comentarios_publicados[0][1]


def test_corrida_merge_imediato_falha_real_com_pr_aberto_propaga_erro() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        88,
        _pr(numero=88, merge_state_status="BLOCKED"),
        _pr(numero=88, merge_state_status="CLEAN"),
        _pr(numero=88, estado="OPEN", mergeable="CONFLICTING", merge_state_status="DIRTY"),
    )
    fake.configurar_erro_merge_imediato(
        88,
        "Falha ao integrar PR #88: GraphQL: Pull Request is not mergeable (mergePullRequest)",
    )

    with pytest.raises(ErroClienteGithubAutoMerge, match="not mergeable"):
        processar_comentario_aprovacao(
            numero_pr=88,
            corpo_comentario="/aprovar",
            autor_comentario="RenatoUtsch",
            id_comentario=207,
            app_slug="aresta-climb-bot",
            cliente=fake,
        )
    assert fake.reacoes_registradas == []


def test_auto_merge_previo_metodo_diferente_desativa_antes_de_aprovar_e_integra() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        88,
        _pr(
            numero=88,
            merge_state_status="BLOCKED",
            auto_merge_ativo=True,
            auto_merge_metodo="merge",
        ),
        _pr(
            numero=88,
            merge_state_status="CLEAN",
            auto_merge_ativo=False,
            auto_merge_metodo=None,
        ),
    )

    res = processar_comentario_aprovacao(
        numero_pr=88,
        corpo_comentario="/aprovar squash",
        autor_comentario="RenatoUtsch",
        id_comentario=208,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "merge_realizado"
    assert fake.auto_merges_desativados == ["PR_kwDO_88"]
    assert len(fake.revisoes_submetidas) == 1
    assert fake.merges_imediatos == [(88, "1111222233334444", "squash")]

    # Se desativar_auto_merge falhar porque o PR acabou de ser mesclado, reconcilia
    fake_merged = ClienteGithubAutoMergeFake()
    fake_merged.registrar_permissao("RenatoUtsch", "admin")
    fake_merged.registrar_detalhes_pr(
        88,
        _pr(numero=88, auto_merge_ativo=True, auto_merge_metodo="merge"),
        _pr(numero=88, estado="MERGED"),
    )
    fake_merged.configurar_erro_desativar_auto_merge("PR_kwDO_88", "Pull request is closed")
    res_merged = processar_comentario_aprovacao(
        numero_pr=88,
        corpo_comentario="/aprovar squash",
        autor_comentario="RenatoUtsch",
        id_comentario=209,
        app_slug="aresta-climb-bot",
        cliente=fake_merged,
    )
    assert res_merged.status == "merge_realizado"
    assert fake_merged.revisoes_submetidas == []

    # Se desativar_auto_merge falhar com PR ainda OPEN, propaga erro (Fail-Fast)
    fake_err = ClienteGithubAutoMergeFake()
    fake_err.registrar_permissao("RenatoUtsch", "admin")
    fake_err.registrar_detalhes_pr(
        88,
        _pr(numero=88, auto_merge_ativo=True, auto_merge_metodo="merge"),
        _pr(numero=88, estado="OPEN", auto_merge_ativo=True, auto_merge_metodo="merge"),
    )
    fake_err.configurar_erro_desativar_auto_merge("PR_kwDO_88", "HTTP 500")
    with pytest.raises(ErroClienteGithubAutoMerge, match="HTTP 500"):
        processar_comentario_aprovacao(
            numero_pr=88,
            corpo_comentario="/aprovar squash",
            autor_comentario="RenatoUtsch",
            id_comentario=210,
            app_slug="aresta-climb-bot",
            cliente=fake_err,
        )


def test_pr_do_bot_com_auto_merge_previo_metodo_diferente_troca_metodo() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        42,
        _pr(
            autor="aresta-climb-bot[bot]",
            revisores_aprovados=("RenatoUtsch",),
            merge_state_status="BLOCKED",
            auto_merge_ativo=True,
            auto_merge_metodo="merge",
        ),
    )

    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/aprovar squash",
        autor_comentario="RenatoUtsch",
        id_comentario=211,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "auto_merge_ativado"
    assert fake.auto_merges_desativados == ["PR_kwDO_42"]
    assert fake.auto_merges_ativados == [("PR_kwDO_42", "1111222233334444", "squash")]


def test_pr_aberto_pelo_proprio_bot_sem_aprovacao_humana_solicita_revisao_na_ui() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        42,
        _pr(autor="aresta-climb-bot[bot]", revisores_aprovados=()),
    )

    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=108,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "aguardando_aprovacao_humana"
    assert fake.revisoes_submetidas == []
    assert fake.reacoes_registradas == [(108, "eyes")]
    assert "Approve" in fake.comentarios_publicados[0][1]


def test_pr_aberto_pelo_proprio_bot_ja_aprovado_por_humano_ativa_auto_merge() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        42,
        _pr(autor="aresta-climb-bot[bot]", revisores_aprovados=("RenatoUtsch",)),
    )

    res = processar_comentario_aprovacao(
        numero_pr=42,
        corpo_comentario="/aprovar",
        autor_comentario="RenatoUtsch",
        id_comentario=109,
        app_slug="aresta-climb-bot",
        cliente=fake,
    )
    assert res.status == "auto_merge_ativado"
    assert fake.revisoes_submetidas == []
    assert fake.auto_merges_ativados == [("PR_kwDO_42", "1111222233334444", "merge")]


def test_revisao_humana_em_pr_do_bot_com_comando_previo_ativa_auto_merge() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_permissao("curioso", "read")
    fake.registrar_detalhes_pr(
        42,
        _pr(autor="aresta-climb-bot[bot]", revisores_aprovados=("RenatoUtsch",)),
    )
    fake.registrar_comentarios_pr(
        42,
        [
            ("curioso", "/aprovar rebase"),
            ("RenatoUtsch", "Olhando..."),
            ("RenatoUtsch", "/aprovar squash"),
        ],
    )
    fake.registrar_arquivos_pr(42, [ArquivoAlteradoPr("docs/guia.md")])

    res = processar_revisao_aprovada(
        numero_pr=42,
        autor_revisao="RenatoUtsch",
        app_slug="aresta-climb-bot",
        cliente=fake,
        prefixos_bloqueados=["peas/"],
    )
    assert res.status == "auto_merge_ativado"
    assert fake.auto_merges_ativados == [("PR_kwDO_42", "1111222233334444", "squash")]


def test_revisao_aprovada_ignora_casos_fora_do_fluxo_bot_ou_bloqueados() -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_permissao("visitante", "read")

    # Revisor é o próprio bot
    assert (
        processar_revisao_aprovada(
            numero_pr=42,
            autor_revisao="aresta-climb-bot[bot]",
            app_slug="aresta-climb-bot",
            cliente=fake,
        ).status
        == "ignorado"
    )

    # Revisor sem escrita
    assert (
        processar_revisao_aprovada(
            numero_pr=42,
            autor_revisao="visitante",
            app_slug="aresta-climb-bot",
            cliente=fake,
        ).status
        == "ignorado"
    )

    # PR não aberto pelo bot
    fake.registrar_detalhes_pr(42, _pr(autor="RenatoUtsch"))
    assert (
        processar_revisao_aprovada(
            numero_pr=42,
            autor_revisao="RenatoUtsch",
            app_slug="aresta-climb-bot",
            cliente=fake,
        ).status
        == "ignorado"
    )

    # PR do bot fechado ou rascunho
    fake.registrar_detalhes_pr(42, _pr(autor="aresta-climb-bot[bot]", estado="CLOSED"))
    assert (
        processar_revisao_aprovada(
            numero_pr=42,
            autor_revisao="RenatoUtsch",
            app_slug="aresta-climb-bot",
            cliente=fake,
        ).status
        == "ignorado"
    )
    fake.registrar_detalhes_pr(42, _pr(autor="aresta-climb-bot[bot]", rascunho=True))
    assert (
        processar_revisao_aprovada(
            numero_pr=42,
            autor_revisao="RenatoUtsch",
            app_slug="aresta-climb-bot",
            cliente=fake,
        ).status
        == "ignorado"
    )

    # PR do bot sem comentário /approve válido
    fake.registrar_detalhes_pr(42, _pr(autor="aresta-climb-bot[bot]"))
    fake.registrar_comentarios_pr(42, [("RenatoUtsch", "Só um comentário")])
    assert (
        processar_revisao_aprovada(
            numero_pr=42,
            autor_revisao="RenatoUtsch",
            app_slug="aresta-climb-bot",
            cliente=fake,
        ).status
        == "ignorado"
    )

    # PR do bot com caminho bloqueado
    fake.registrar_comentarios_pr(42, [("RenatoUtsch", "/aprovar")])
    fake.registrar_arquivos_pr(42, [ArquivoAlteradoPr("peas/PEA-0001.md")])
    assert (
        processar_revisao_aprovada(
            numero_pr=42,
            autor_revisao="RenatoUtsch",
            app_slug="aresta-climb-bot",
            cliente=fake,
            prefixos_bloqueados=["peas/"],
        ).status
        == "recusado_caminho_bloqueado"
    )

    # PR do bot com conflito
    fake.registrar_detalhes_pr(42, _pr(autor="aresta-climb-bot[bot]", mergeable="CONFLICTING"))
    fake.registrar_arquivos_pr(42, [ArquivoAlteradoPr("README.md")])
    assert (
        processar_revisao_aprovada(
            numero_pr=42,
            autor_revisao="RenatoUtsch",
            app_slug="aresta-climb-bot",
            cliente=fake,
            prefixos_bloqueados=["peas/"],
        ).status
        == "recusado_conflito"
    )


def test_cliente_github_real_traduz_respostas_rest_graphql_e_erros() -> None:
    comandos: list[list[str]] = []

    def executor(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        comandos.append(cmd)
        if any("/collaborators/" in arg for arg in cmd):
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"permission": "admin"}), stderr=""
            )
        if "graphql" in cmd and any("latestReviews" in arg for arg in cmd):
            numero_req = 8 if "number=8" in cmd else 7
            auto_merge_payload = None if numero_req == 8 else {"mergeMethod": "MERGE"}
            payload = {
                "data": {
                    "repository": {
                        "pullRequest": {
                            "id": f"PR_node_{numero_req}",
                            "number": numero_req,
                            "state": "OPEN",
                            "isDraft": False,
                            "headRefOid": "deadbeef1234",
                            "mergeable": "MERGEABLE",
                            "mergeStateStatus": "BLOCKED",
                            "autoMergeRequest": auto_merge_payload,
                            "author": {"__typename": "Bot", "login": "aresta-climb-triagem"},
                            "latestReviews": {
                                "nodes": [
                                    {
                                        "state": "APPROVED",
                                        "author": {"__typename": "User", "login": "RenatoUtsch"},
                                    },
                                    {
                                        "state": "COMMENTED",
                                        "author": {"__typename": "User", "login": "eduardoutsch"},
                                    },
                                    {
                                        "state": "APPROVED",
                                        "author": {"__typename": "Bot", "login": "outro-bot"},
                                    },
                                    {
                                        "state": "APPROVED",
                                        "author": None,
                                    },
                                ]
                            },
                        }
                    }
                }
            }
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")
        if any("/files?per_page=100" in arg for arg in cmd):
            paginas = [
                [{"filename": "a.py"}],
                [{"filename": "b.py", "previous_filename": "peas/antigo.md"}],
            ]
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(paginas), stderr="")
        if any("/comments?per_page=100" in arg for arg in cmd):
            paginas_comentarios: list[list[dict[str, object]]] = [
                [{"user": {"login": "RenatoUtsch"}, "body": "/aprovar"}]
            ]
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps(paginas_comentarios), stderr=""
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")

    cliente = ClienteGithubAutoMerge("aresta-climb/aresta_app", executor_comando=executor)
    assert cliente.obter_permissao_usuario("RenatoUtsch") == "admin"

    pr = cliente.obter_detalhes_pr(7)
    assert pr.autor == "aresta-climb-triagem[bot]"
    assert pr.auto_merge_ativo is True
    assert pr.auto_merge_metodo == "merge"
    assert pr.revisores_aprovados == ("RenatoUtsch", "outro-bot[bot]")

    pr_sem_auto = cliente.obter_detalhes_pr(8)
    assert pr_sem_auto.auto_merge_ativo is False
    assert pr_sem_auto.auto_merge_metodo is None

    arquivos = cliente.listar_arquivos_pr(7)
    assert arquivos == [
        ArquivoAlteradoPr("a.py", None),
        ArquivoAlteradoPr("b.py", "peas/antigo.md"),
    ]
    assert cliente.listar_comentarios_pr(7) == [("RenatoUtsch", "/aprovar")]

    cliente.submeter_revisao_aprovada(7, "deadbeef1234", "ok")
    cliente.ativar_auto_merge("PR_node_7", "deadbeef1234", "squash")
    cliente.desativar_auto_merge("PR_node_7")
    cliente.realizar_merge_imediato(7, "deadbeef1234", "merge")
    cliente.comentar_pr(7, "pronto")
    cliente.reagir_comentario(55, "rocket")
    assert any("--match-head-commit" in cmd for cmd in comandos)


def test_cliente_github_real_trata_falhas_http_graphql_e_clean_status() -> None:
    def executor_404(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="HTTP 404 Not Found")

    cliente_404 = ClienteGithubAutoMerge("aresta-climb/aresta_app", executor_comando=executor_404)
    assert cliente_404.obter_permissao_usuario("externo") == "none"

    def executor_erro_generico(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="HTTP 500 Internal Error")

    cliente_err = ClienteGithubAutoMerge(
        "aresta-climb/aresta_app", executor_comando=executor_erro_generico
    )
    with pytest.raises(ErroClienteGithubAutoMerge):
        cliente_err.obter_permissao_usuario("alguem")
    with pytest.raises(ErroClienteGithubAutoMerge):
        cliente_err.obter_detalhes_pr(1)
    with pytest.raises(ErroClienteGithubAutoMerge):
        cliente_err.listar_arquivos_pr(1)
    with pytest.raises(ErroClienteGithubAutoMerge):
        cliente_err.listar_comentarios_pr(1)
    with pytest.raises(ErroClienteGithubAutoMerge):
        cliente_err.submeter_revisao_aprovada(1, "sha", "ok")
    with pytest.raises(ErroClienteGithubAutoMerge):
        cliente_err.ativar_auto_merge("id", "sha", "merge")
    with pytest.raises(ErroClienteGithubAutoMerge):
        cliente_err.desativar_auto_merge("id")
    with pytest.raises(ErroClienteGithubAutoMerge):
        cliente_err.realizar_merge_imediato(1, "sha", "merge")
    with pytest.raises(ErroClienteGithubAutoMerge):
        cliente_err.comentar_pr(1, "oi")
    with pytest.raises(ErroClienteGithubAutoMerge):
        cliente_err.reagir_comentario(1, "rocket")

    def executor_clean(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            cmd,
            1,
            stdout='{"errors":[{"message":"Pull request is in clean status"}]}',
            stderr="gh: Pull request is in clean status",
        )

    cliente_clean = ClienteGithubAutoMerge(
        "aresta-climb/aresta_app", executor_comando=executor_clean
    )
    with pytest.raises(ErroPrJaProntoParaMerge):
        cliente_clean.ativar_auto_merge("PR_node_7", "sha", "merge")

    def executor_unstable(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            cmd,
            1,
            stdout='{"errors":[{"message":"Pull request Pull request is in unstable status"}]}',
            stderr="gh: Pull request Pull request is in unstable status",
        )

    cliente_unstable = ClienteGithubAutoMerge(
        "aresta-climb/arestaclimb.com", executor_comando=executor_unstable
    )
    with pytest.raises(ErroPrJaProntoParaMerge):
        cliente_unstable.ativar_auto_merge("PR_node_13", "sha", "merge")

    def executor_pr_nulo(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout=json.dumps({"data": {"repository": {"pullRequest": None}}}),
            stderr="",
        )

    cliente_nulo = ClienteGithubAutoMerge(
        "aresta-climb/aresta_app", executor_comando=executor_pr_nulo
    )
    with pytest.raises(ErroClienteGithubAutoMerge, match="não encontrado"):
        cliente_nulo.obter_detalhes_pr(999)

    with pytest.raises(ValueError, match="owner/repo"):
        ClienteGithubAutoMerge("nome_invalido")


def test_executar_cli_despacha_comentario_e_revisao(
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = ClienteGithubAutoMergeFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_detalhes_pr(
        42,
        _pr(merge_state_status="BLOCKED"),
        _pr(merge_state_status="BLOCKED"),
    )
    fake.registrar_arquivos_pr(42, [ArquivoAlteradoPr("src/app.dart")])

    codigo = executar_cli(
        [
            "processar-comentario",
            "--repo",
            "aresta-climb/aresta_app",
            "--pr",
            "42",
            "--autor",
            "RenatoUtsch",
            "--comentario-id",
            "500",
            "--corpo",
            "/aprovar",
            "--app-slug",
            "aresta-climb-bot",
            "--caminhos-bloqueados",
            "peas/\ndocs/restrito/",
        ],
        cliente=fake,
    )
    assert codigo == 0
    assert "auto_merge_ativado" in capsys.readouterr().out

    fake_rev = ClienteGithubAutoMergeFake()
    fake_rev.registrar_permissao("RenatoUtsch", "admin")
    fake_rev.registrar_detalhes_pr(
        42,
        _pr(autor="aresta-climb-bot[bot]", revisores_aprovados=("RenatoUtsch",)),
    )
    fake_rev.registrar_comentarios_pr(42, [("RenatoUtsch", "/approve")])

    codigo_rev = executar_cli(
        [
            "processar-revisao",
            "--repo",
            "aresta-climb/aresta_app",
            "--pr",
            "42",
            "--autor-revisao",
            "RenatoUtsch",
            "--app-slug",
            "aresta-climb-bot",
            "--caminhos-bloqueados",
            "",
        ],
        cliente=fake_rev,
    )
    assert codigo_rev == 0
    assert "auto_merge_ativado" in capsys.readouterr().out
