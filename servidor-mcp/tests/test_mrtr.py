import secrets
import time
from contextlib import ExitStack
from unittest import TestCase, mock

from jsonschema import Draft202012Validator
from mcp.server.request_state import InvalidRequestState
from starlette.testclient import TestClient
from test_consultas import (
    AQUARIO,
    CONSULTAR,
    DADOS,
    GARAGEM,
    RESERVAR,
    Contrato,
    argumentos,
    disponibilidade,
    local,
)
from test_transporte import (
    CAPACIDADES,
    TRACE,
    pedido,
    porta_livre,
    servidor_http,
)

FUSCA = "sala-fusca"
PORAO = "sala-porao"
MIRANTE = "sala-mirante"
CHAVE_ELICITACAO_ESPERADA = "escolha_de_sala"
SEM_ALTERNATIVAS = "Sem alternativas disponiveis no intervalo"
AUDIENCE_ESPERADO = "central-de-salas"
TTL_ESPERADO = 900.0
CAP_FORM = {"elicitation": {"form": {}}}
REQUIRED_FORM = {"requiredCapabilities": CAP_FORM}


def pedido_cap(metodo, capabilities=None, traceparent=None, **params):
    corpo, headers = pedido(metodo, **params)
    meta = corpo["params"]["_meta"]
    if capabilities is not None:
        meta[CAPACIDADES] = capabilities
    if traceparent is not None:
        meta["traceparent"] = traceparent
    return corpo, headers


def pedido_retry(
    args,
    chave_elicitacao=None,
    resposta=None,
    token=None,
    capabilities=CAP_FORM,
    traceparent=None,
    input_responses=...,
    id_anterior=None,
    name=RESERVAR,
):
    params = {"name": name, "arguments": args}
    if input_responses is not ...:
        params["inputResponses"] = input_responses
    elif chave_elicitacao is not None and resposta is not None:
        params["inputResponses"] = {chave_elicitacao: resposta}
    if token is not None:
        params["requestState"] = token
    corpo, headers = pedido_cap(
        "tools/call",
        capabilities=capabilities,
        traceparent=traceparent,
        **params,
    )
    if id_anterior is not None and corpo["id"] == id_anterior:
        corpo["id"] = f"{corpo['id']}-retry"
    return corpo, headers


def adulterar_token(token):
    sufixo = "A" * 6 if not token.endswith("A" * 6) else "B" * 6
    return token[:-6] + sufixo


def montar_app(dados, chave):
    from consultas import registrar_consultas
    from mrtr import criar_mrtr
    from reservas import registrar_reservas
    from servidor import ConfigMCP
    from transporte import Registro, criar_app, criar_seguranca

    registro = Registro()
    registrar_consultas(registro, dados)
    ao_conflitar, ao_retomar = criar_mrtr(dados)
    registrar_reservas(
        registro, dados, ao_conflitar=ao_conflitar, ao_retomar=ao_retomar
    )
    seguranca = criar_seguranca(chave)
    config = ConfigMCP(7301, chave)
    app = criar_app(
        config, registro, lambda evento, **campos: None, seguranca=seguranca
    )
    return app, seguranca


class Unidade(TestCase):
    def test_calcular_alternativas(self):
        from consultas import validar_intervalo
        from dominio import carregar_dados
        from mrtr import calcular_alternativas
        from reservas import criar_reserva

        dados_base = carregar_dados(DADOS)
        ini14, fim15 = validar_intervalo(
            dados_base, GARAGEM, local("14:00"), local("15:00")
        )
        self.assertEqual(
            calcular_alternativas(dados_base, GARAGEM, ini14, fim15),
            [FUSCA, MIRANTE],
        )

        # Adjacência: reserva em Fusca 15h–16h não elimina alternativa para 14h–15h.
        dados_adj = carregar_dados(DADOS)
        criar_reserva(dados_adj, FUSCA, local("15:00"), local("16:00"), "Doc")
        self.assertEqual(
            calcular_alternativas(dados_adj, GARAGEM, ini14, fim15),
            [FUSCA, MIRANTE],
        )

        # Limite de 3 e ordenação por (capacidade, id) no Aquário 09h–10h.
        dados_aquario = carregar_dados(DADOS)
        criar_reserva(dados_aquario, AQUARIO, local("09:00"), local("10:00"), "Doc")
        ini09, fim10 = validar_intervalo(
            dados_aquario, AQUARIO, local("09:00"), local("10:00")
        )
        alternativas_aquario = calcular_alternativas(
            dados_aquario, AQUARIO, ini09, fim10
        )
        self.assertEqual(alternativas_aquario, [PORAO, FUSCA, GARAGEM])
        self.assertNotIn(AQUARIO, alternativas_aquario)

        # 1 alternativa: Garagem 14h–15h com Fusca ocupada no mesmo intervalo.
        dados_unica = carregar_dados(DADOS)
        criar_reserva(dados_unica, FUSCA, local("14:00"), local("15:00"), "Biff")
        self.assertEqual(
            calcular_alternativas(dados_unica, GARAGEM, ini14, fim15),
            [MIRANTE],
        )

        # 0 alternativas: Mirante (cap. 20) ocupada 11h–12h.
        dados_vazio = carregar_dados(DADOS)
        criar_reserva(dados_vazio, MIRANTE, local("11:00"), local("12:00"), "Doc")
        ini11, fim12 = validar_intervalo(
            dados_vazio, MIRANTE, local("11:00"), local("12:00")
        )
        self.assertEqual(
            calcular_alternativas(dados_vazio, MIRANTE, ini11, fim12),
            [],
        )

    def test_suporta_elicitation_form(self):
        from mrtr import suporta_elicitation_form

        for cap in (
            {"elicitation": {"form": {}}},
            {"elicitation": {}},
            {"elicitation": {"form": {}, "url": {}}},
        ):
            with self.subTest(cap=cap, esperado=True):
                self.assertIs(suporta_elicitation_form(cap), True)

        for cap in (
            {},
            {"elicitation": {"url": {}}},
            {"elicitation": None},
            {"elicitation": "invalido"},
        ):
            with self.subTest(cap=cap, esperado=False):
                self.assertIs(suporta_elicitation_form(cap), False)

    def test_seguranca_ttl_e_identidade(self):
        from transporte import AUDIENCE, TTL_REQUEST_STATE, criar_seguranca

        self.assertEqual(AUDIENCE, AUDIENCE_ESPERADO)
        self.assertEqual(TTL_REQUEST_STATE, TTL_ESPERADO)

        chave1 = secrets.token_bytes(32)
        chave2 = secrets.token_bytes(32)
        while chave2 == chave1:
            chave2 = secrets.token_bytes(32)

        seg1 = criar_seguranca(chave1)
        seg2 = criar_seguranca(chave1)
        seg3 = criar_seguranca(chave2)

        self.assertEqual(seg1.ttl, 900.0)
        self.assertEqual(seg1.audience, AUDIENCE_ESPERADO)

        payload = b'{"tool":"reservar_sala"}'
        token = seg1.codec.seal(payload)
        self.assertTrue(token.startswith("v1."))
        self.assertEqual(seg2.codec.unseal(token), payload)
        with self.assertRaises(InvalidRequestState):
            seg3.codec.unseal(token)


class BaseMRTR(Contrato):
    def conferir_input_required(self, resultado, alternativas):
        self.assertEqual(resultado["resultType"], "input_required")
        self.assertNotIn("isError", resultado)
        token = resultado["requestState"]
        self.assertIsInstance(token, str)
        self.assertTrue(token.startswith("v1."))

        requests = resultado["inputRequests"]
        self.assertEqual(len(requests), 1)
        (chave_elicitacao,) = requests.keys()
        self.assertEqual(chave_elicitacao, CHAVE_ELICITACAO_ESPERADA)

        req = requests[chave_elicitacao]
        self.assertEqual(req["method"], "elicitation/create")
        params = req["params"]
        self.assertEqual(params["mode"], "form")
        self.assertIsInstance(params["message"], str)
        self.assertTrue(params["message"].strip())

        schema = params["requestedSchema"]
        Draft202012Validator.check_schema(schema)
        self.assertEqual(schema["type"], "object")
        self.assertEqual(schema["required"], ["sala"])
        props = schema["properties"]
        self.assertEqual(list(props.keys()), ["sala"])
        sala_schema = props["sala"]
        self.assertEqual(sala_schema["type"], "string")
        self.assertEqual(sala_schema["enum"], alternativas)
        return chave_elicitacao, token

    def conferir_sem_alternativas(self, resultado):
        self.assertEqual(resultado["resultType"], "complete")
        self.assertIs(resultado["isError"], True)
        self.assertNotIn("structuredContent", resultado)
        self.assertNotIn("inputRequests", resultado)
        self.assertNotIn("requestState", resultado)
        self.assertEqual(
            resultado["content"], [{"type": "text", "text": SEM_ALTERNATIVAS}]
        )

    def conferir_recusado(self, resultado, schema):
        self.conferir_saida(
            resultado,
            schema,
            {
                "reserva": None,
                "reservado": False,
                "sala": None,
                "inicio": None,
                "fim": None,
                "responsavel": None,
                "politica": None,
                "motivo": "recusado",
            },
        )


class IntegracaoMRTR(BaseMRTR):
    def setUp(self):
        from dominio import carregar_dados

        self.dados = carregar_dados(DADOS)
        self.chave = secrets.token_bytes(32)
        app, self.seguranca = montar_app(self.dados, self.chave)
        recursos = ExitStack()
        self.addCleanup(recursos.close)
        self.cliente = recursos.enter_context(
            TestClient(app, base_url="http://127.0.0.1:7301")
        )

    def schemas(self):
        tools = self.sucesso(*pedido("tools/list"))["tools"]
        return {tool["name"]: tool["outputSchema"] for tool in tools}

    def input_required(self, corpo, headers):
        rpc = self.resposta(corpo, headers, 200, corpo["id"])
        self.assertNotIn("error", rpc)
        return rpc["result"]

    def disparar_conflito(
        self, sala, inicio, fim, responsavel, alternativas, traceparent=None
    ):
        args = {**argumentos(sala, inicio, fim), "responsavel": responsavel}
        corpo, headers = pedido_cap(
            "tools/call",
            capabilities=CAP_FORM,
            traceparent=traceparent,
            name=RESERVAR,
            arguments=args,
        )
        resultado = self.input_required(corpo, headers)
        chave_elicitacao, token = self.conferir_input_required(resultado, alternativas)
        return args, corpo["id"], chave_elicitacao, token

    def test_conflito_input_required(self):
        from dominio import carregar_dados

        self.disparar_conflito(
            GARAGEM,
            local("14:00"),
            local("15:00"),
            "Marty",
            [FUSCA, MIRANTE],
            traceparent=TRACE,
        )
        self.assertEqual(self.dados, carregar_dados(DADOS))
        self.assertEqual(self.dados.proximo_id(), "res-0003")

    def test_alternativa_unica_e_limite_tres(self):
        from dominio import carregar_dados
        from reservas import criar_reserva

        # Cenário 1: Aquário ocupado 09h–10h -> 4 candidatas, limite 3.
        criar_reserva(self.dados, AQUARIO, local("09:00"), local("10:00"), "Doc")
        self.disparar_conflito(
            AQUARIO,
            local("09:00"),
            local("10:00"),
            "Marty",
            [PORAO, FUSCA, GARAGEM],
        )

        # Cenário 2: Garagem e Fusca ocupadas 14h–15h -> apenas Mirante livre.
        dados_unica = carregar_dados(DADOS)
        criar_reserva(dados_unica, FUSCA, local("14:00"), local("15:00"), "Biff")
        app_unica, _ = montar_app(dados_unica, self.chave)
        with TestClient(app_unica, base_url="http://127.0.0.1:7301") as cliente_unica:
            anterior = self.cliente
            self.cliente = cliente_unica
            try:
                self.disparar_conflito(
                    GARAGEM,
                    local("14:00"),
                    local("15:00"),
                    "Marty",
                    [MIRANTE],
                )
            finally:
                self.cliente = anterior

    def test_capacidade_elicitation(self):
        from dominio import carregar_dados

        args = {
            **argumentos(GARAGEM, local("14:00"), local("15:00")),
            "responsavel": "Marty",
        }
        for cap in ({}, {"elicitation": {"url": {}}}, {"elicitation": None}):
            with self.subTest(cap=cap, esperado="erro"):
                corpo, headers = pedido_cap(
                    "tools/call",
                    capabilities=cap,
                    name=RESERVAR,
                    arguments=args,
                )
                erro = self.erro(-32021, corpo, headers)
                self.assertEqual(erro["data"], REQUIRED_FORM)

        for cap in ({"elicitation": {}}, {"elicitation": {"form": {}, "url": {}}}):
            with self.subTest(cap=cap, esperado="input_required"):
                corpo, headers = pedido_cap(
                    "tools/call",
                    capabilities=cap,
                    name=RESERVAR,
                    arguments=args,
                )
                self.conferir_input_required(
                    self.input_required(corpo, headers), [FUSCA, MIRANTE]
                )

        self.assertEqual(self.dados, carregar_dados(DADOS))
        self.assertEqual(self.dados.proximo_id(), "res-0003")

    def test_retry_accept_conclui_reserva(self):
        schemas = self.schemas()
        args, id1, chave_elicitacao, token = self.disparar_conflito(
            FUSCA,
            local("16:00"),
            local("17:00"),
            "Jennifer",
            [GARAGEM, MIRANTE],
        )
        retry, headers = pedido_retry(
            args,
            chave_elicitacao=chave_elicitacao,
            resposta={"action": "accept", "content": {"sala": GARAGEM}},
            token=token,
            id_anterior=id1,
        )
        resultado = self.sucesso(retry, headers)
        self.conferir_saida(
            resultado,
            schemas[RESERVAR],
            {
                "reserva": "res-0003",
                "reservado": True,
                "sala": GARAGEM,
                "inicio": args["inicio"],
                "fim": args["fim"],
                "responsavel": "Jennifer",
                "politica": "2026-11-01",
                "motivo": None,
            },
        )
        consulta = self.sucesso(
            *pedido(
                "tools/call",
                name=CONSULTAR,
                arguments=argumentos(GARAGEM, local("16:00"), local("17:00")),
            )
        )
        self.conferir_saida(
            consulta,
            schemas[CONSULTAR],
            disponibilidade(
                GARAGEM,
                {
                    "id": "res-0003",
                    "sala": GARAGEM,
                    "inicio": args["inicio"],
                    "fim": args["fim"],
                    "responsavel": "Jennifer",
                },
            ),
        )

    def test_token_adulterado_e_expirado(self):
        schemas = self.schemas()
        agora = time.time()
        with mock.patch("mcp.server.request_state.time.time", return_value=agora):
            args, id1, chave_elicitacao, token = self.disparar_conflito(
                GARAGEM,
                local("14:00"),
                local("15:00"),
                "Marty",
                [FUSCA, MIRANTE],
            )

        # (a) Token adulterado nos últimos 6 caracteres.
        retry_adulterado, headers = pedido_retry(
            args,
            chave_elicitacao=chave_elicitacao,
            resposta={"action": "accept", "content": {"sala": FUSCA}},
            token=adulterar_token(token),
            id_anterior=id1,
        )
        self.erro(-32602, retry_adulterado, headers)

        # (b) Token intacto apresentado após 901 s (TTL = 900 s).
        with mock.patch(
            "mcp.server.request_state.time.time", return_value=agora + 901.0
        ):
            retry_expirado, headers = pedido_retry(
                args,
                chave_elicitacao=chave_elicitacao,
                resposta={"action": "accept", "content": {"sala": FUSCA}},
                token=token,
                id_anterior=id1,
            )
            self.erro(-32602, retry_expirado, headers)

        # (c) Nenhuma reserva foi gravada.
        consulta = self.sucesso(
            *pedido(
                "tools/call",
                name=CONSULTAR,
                arguments=argumentos(FUSCA, local("14:00"), local("15:00")),
            )
        )
        self.conferir_saida(consulta, schemas[CONSULTAR], disponibilidade(FUSCA))
        self.assertEqual(self.dados.proximo_id(), "res-0003")

    def test_argumentos_e_tool_adulterados(self):
        from reservas import criar_reserva

        schemas = self.schemas()
        criar_reserva(self.dados, GARAGEM, local("09:00"), local("10:00"), "Ocupante")
        _, id1, chave_elicitacao, token = self.disparar_conflito(
            GARAGEM,
            local("09:00"),
            local("10:00"),
            "Doc",
            [FUSCA, MIRANTE],
        )

        # (a) Argumentos adulterados para sala-mirante 13h–14h Biff.
        args_adulterados = {
            **argumentos(MIRANTE, local("13:00"), local("14:00")),
            "responsavel": "Biff",
        }
        retry, headers = pedido_retry(
            args_adulterados,
            chave_elicitacao=chave_elicitacao,
            resposta={"action": "accept", "content": {"sala": FUSCA}},
            token=token,
            id_anterior=id1,
        )
        self.erro(-32602, retry, headers)

        # (b) Mesmo token apresentado em outras ferramentas.
        for tool_name, tool_args in (
            ("listar_salas", {}),
            (CONSULTAR, argumentos(GARAGEM, local("09:00"), local("10:00"))),
        ):
            with self.subTest(tool=tool_name):
                corpo, headers = pedido_retry(
                    tool_args,
                    chave_elicitacao=chave_elicitacao,
                    resposta={"action": "accept", "content": {"sala": FUSCA}},
                    token=token,
                    id_anterior=id1,
                    name=tool_name,
                )
                self.erro(-32602, corpo, headers)

        # (c) Nenhuma gravação indevida.
        for sala, ini, fim in (
            (MIRANTE, local("13:00"), local("14:00")),
            (FUSCA, local("09:00"), local("10:00")),
        ):
            consulta = self.sucesso(
                *pedido(
                    "tools/call",
                    name=CONSULTAR,
                    arguments=argumentos(sala, ini, fim),
                )
            )
            self.conferir_saida(consulta, schemas[CONSULTAR], disponibilidade(sala))
        self.assertEqual(self.dados.proximo_id(), "res-0004")

    def test_retry_recusa_e_cancelamento(self):
        schemas = self.schemas()
        for acao in ("decline", "cancel"):
            with self.subTest(acao=acao):
                args, id1, chave_elicitacao, token = self.disparar_conflito(
                    GARAGEM,
                    local("14:00"),
                    local("15:00"),
                    "Marty",
                    [FUSCA, MIRANTE],
                )
                retry, headers = pedido_retry(
                    args,
                    chave_elicitacao=chave_elicitacao,
                    resposta={"action": acao},
                    token=token,
                    id_anterior=id1,
                )
                self.conferir_recusado(self.sucesso(retry, headers), schemas[RESERVAR])

        for sala in (FUSCA, MIRANTE):
            consulta = self.sucesso(
                *pedido(
                    "tools/call",
                    name=CONSULTAR,
                    arguments=argumentos(sala, local("14:00"), local("15:00")),
                )
            )
            self.conferir_saida(consulta, schemas[CONSULTAR], disponibilidade(sala))
        self.assertEqual(self.dados.proximo_id(), "res-0003")

    def test_conflito_sem_alternativas(self):
        from reservas import criar_reserva

        criar_reserva(self.dados, MIRANTE, local("11:00"), local("12:00"), "Doc")
        args = {
            **argumentos(MIRANTE, local("11:00"), local("12:00")),
            "responsavel": "Marty",
        }
        for cap in (CAP_FORM, {}):
            with self.subTest(cap=cap):
                corpo, headers = pedido_cap(
                    "tools/call",
                    capabilities=cap,
                    name=RESERVAR,
                    arguments=args,
                )
                self.conferir_sem_alternativas(self.sucesso(corpo, headers))
        self.assertEqual(len(self.dados.reservas), 3)
        self.assertEqual(self.dados.proximo_id(), "res-0004")

    def test_retry_entradas_invalidas(self):
        args, id1, chave_elicitacao, token = self.disparar_conflito(
            GARAGEM,
            local("14:00"),
            local("15:00"),
            "Marty",
            [FUSCA, MIRANTE],
        )
        accept_fusca = {"action": "accept", "content": {"sala": FUSCA}}
        casos = [
            (
                "inputResponses sem requestState",
                {
                    "chave_elicitacao": chave_elicitacao,
                    "resposta": accept_fusca,
                    "token": None,
                },
            ),
            (
                "requestState sem inputResponses",
                {"token": token, "input_responses": ...},
            ),
            (
                "chave desconhecida em inputResponses",
                {
                    "input_responses": {"chave_inexistente": accept_fusca},
                    "token": token,
                },
            ),
            (
                "chave extra em inputResponses",
                {
                    "input_responses": {
                        chave_elicitacao: accept_fusca,
                        "chave_extra": accept_fusca,
                    },
                    "token": token,
                },
            ),
            (
                "accept sem content",
                {
                    "chave_elicitacao": chave_elicitacao,
                    "resposta": {"action": "accept"},
                    "token": token,
                },
            ),
            (
                "sala fora das alternativas seladas",
                {
                    "chave_elicitacao": chave_elicitacao,
                    "resposta": {"action": "accept", "content": {"sala": AQUARIO}},
                    "token": token,
                },
            ),
        ]
        for descricao, kwargs in casos:
            with self.subTest(caso=descricao):
                corpo, headers = pedido_retry(args, id_anterior=id1, **kwargs)
                self.erro(-32602, corpo, headers)
        self.assertEqual(self.dados.proximo_id(), "res-0003")

    def test_alternativa_ocupada_na_retomada(self):
        from reservas import criar_reserva

        schemas = self.schemas()
        args, id1, chave_elicitacao, token = self.disparar_conflito(
            GARAGEM,
            local("14:00"),
            local("15:00"),
            "Marty",
            [FUSCA, MIRANTE],
        )
        criar_reserva(self.dados, FUSCA, local("14:00"), local("15:00"), "Biff")

        retry, headers = pedido_retry(
            args,
            chave_elicitacao=chave_elicitacao,
            resposta={"action": "accept", "content": {"sala": FUSCA}},
            token=token,
            id_anterior=id1,
        )
        resultado = self.sucesso(retry, headers)
        self.assertEqual(resultado["resultType"], "complete")
        self.assertIs(resultado["isError"], True)
        self.assertNotIn("structuredContent", resultado)
        self.assertNotIn("inputRequests", resultado)
        self.assertNotIn("requestState", resultado)
        (bloco,) = resultado["content"]
        self.assertEqual(bloco["type"], "text")
        self.assertIn(FUSCA, bloco["text"])
        self.assertIn("deixou de estar disponivel", bloco["text"])

        fusca = self.sucesso(
            *pedido(
                "tools/call",
                name=CONSULTAR,
                arguments=argumentos(FUSCA, local("14:00"), local("15:00")),
            )
        )
        self.conferir_saida(
            fusca,
            schemas[CONSULTAR],
            disponibilidade(
                FUSCA,
                {
                    "id": "res-0003",
                    "sala": FUSCA,
                    "inicio": local("14:00"),
                    "fim": local("15:00"),
                    "responsavel": "Biff",
                },
            ),
        )
        mirante = self.sucesso(
            *pedido(
                "tools/call",
                name=CONSULTAR,
                arguments=argumentos(MIRANTE, local("14:00"), local("15:00")),
            )
        )
        self.conferir_saida(mirante, schemas[CONSULTAR], disponibilidade(MIRANTE))
        self.assertEqual(self.dados.proximo_id(), "res-0004")


class RetomadaReiniciada(BaseMRTR):
    def test_retomada_sala_original_livre(self):
        from dominio import carregar_dados
        from reservas import criar_reserva

        chave = secrets.token_bytes(32)
        dados1 = carregar_dados(DADOS)
        criar_reserva(dados1, GARAGEM, local("09:00"), local("10:00"), "Ocupante")
        app1, _ = montar_app(dados1, chave)

        args = {
            **argumentos(GARAGEM, local("09:00"), local("10:00")),
            "responsavel": "Doc",
        }
        with TestClient(app1, base_url="http://127.0.0.1:7301") as cliente1:
            self.cliente = cliente1
            corpo, headers = pedido_cap(
                "tools/call",
                capabilities=CAP_FORM,
                name=RESERVAR,
                arguments=args,
            )
            rpc = self.resposta(corpo, headers, 200, corpo["id"])
            self.assertNotIn("error", rpc)
            chave_elicitacao, token = self.conferir_input_required(
                rpc["result"], [FUSCA, MIRANTE]
            )
            id1 = corpo["id"]

        dados2 = carregar_dados(DADOS)
        app2, _ = montar_app(dados2, chave)
        with TestClient(app2, base_url="http://127.0.0.1:7301") as cliente2:
            self.cliente = cliente2
            tools = self.sucesso(*pedido("tools/list"))["tools"]
            schemas = {tool["name"]: tool["outputSchema"] for tool in tools}

            retry, headers = pedido_retry(
                args,
                chave_elicitacao=chave_elicitacao,
                resposta={"action": "accept", "content": {"sala": FUSCA}},
                token=token,
                id_anterior=id1,
            )
            resultado = self.sucesso(retry, headers)
            self.conferir_saida(
                resultado,
                schemas[RESERVAR],
                {
                    "reserva": "res-0003",
                    "reservado": True,
                    "sala": FUSCA,
                    "inicio": args["inicio"],
                    "fim": args["fim"],
                    "responsavel": "Doc",
                    "politica": "2026-11-01",
                    "motivo": None,
                },
            )
            garagem = self.sucesso(
                *pedido(
                    "tools/call",
                    name=CONSULTAR,
                    arguments=argumentos(GARAGEM, local("09:00"), local("10:00")),
                )
            )
            self.conferir_saida(garagem, schemas[CONSULTAR], disponibilidade(GARAGEM))
            fusca = self.sucesso(
                *pedido(
                    "tools/call",
                    name=CONSULTAR,
                    arguments=argumentos(FUSCA, local("09:00"), local("10:00")),
                )
            )
            self.conferir_saida(
                fusca,
                schemas[CONSULTAR],
                disponibilidade(
                    FUSCA,
                    {
                        "id": "res-0003",
                        "sala": FUSCA,
                        "inicio": args["inicio"],
                        "fim": args["fim"],
                        "responsavel": "Doc",
                    },
                ),
            )


class ProcessoMRTR(BaseMRTR):
    def _enviar_ok(self, enviar, corpo, headers):
        status, rpc = enviar(corpo, headers)
        self.assertEqual(status, 200)
        self.assertEqual(rpc["jsonrpc"], "2.0")
        self.assertEqual(rpc["id"], corpo["id"])
        self.assertNotIn("error", rpc)
        return rpc["result"]

    def _enviar_erro(self, enviar, codigo, corpo, headers):
        status, rpc = enviar(corpo, headers)
        self.assertEqual(status, 400)
        self.assertEqual(rpc["jsonrpc"], "2.0")
        self.assertEqual(rpc["id"], corpo["id"])
        self.assertNotIn("result", rpc)
        self.assertEqual(rpc["error"]["code"], codigo)
        return rpc["error"]

    def test_processo_mrtr_e_reinicio(self):
        chave_fixa = secrets.token_hex(32)
        tokens_emitidos = []

        with servidor_http(self, porta_livre(), chave=chave_fixa) as (
            enviar,
            registros1,
        ):
            tools = self._enviar_ok(enviar, *pedido("tools/list"))["tools"]
            schemas = {tool["name"]: tool["outputSchema"] for tool in tools}

            # Validador 13/14: conflito em Garagem 14h–15h.
            args_garagem = {
                **argumentos(GARAGEM, local("14:00"), local("15:00")),
                "responsavel": "Marty",
            }
            c13, h13 = pedido_cap(
                "tools/call",
                capabilities=CAP_FORM,
                traceparent=TRACE,
                name=RESERVAR,
                arguments=args_garagem,
            )
            chave_elicitacao, token13 = self.conferir_input_required(
                self._enviar_ok(enviar, c13, h13), [FUSCA, MIRANTE]
            )
            tokens_emitidos.append(token13)

            # Validador 15: mesmo conflito sem capability -> -32021.
            c15, h15 = pedido_cap(
                "tools/call",
                capabilities={},
                name=RESERVAR,
                arguments=args_garagem,
            )
            erro15 = self._enviar_erro(enviar, -32021, c15, h15)
            self.assertEqual(erro15["data"], REQUIRED_FORM)

            # Validador 16: conflito em Fusca 16h–17h aceitando Garagem.
            args_fusca = {
                **argumentos(FUSCA, local("16:00"), local("17:00")),
                "responsavel": "Jennifer",
            }
            c16_ini, h16_ini = pedido_cap(
                "tools/call",
                capabilities=CAP_FORM,
                name=RESERVAR,
                arguments=args_fusca,
            )
            chave16, token16 = self.conferir_input_required(
                self._enviar_ok(enviar, c16_ini, h16_ini), [GARAGEM, MIRANTE]
            )
            tokens_emitidos.append(token16)
            c16, h16 = pedido_retry(
                args_fusca,
                chave_elicitacao=chave16,
                resposta={"action": "accept", "content": {"sala": GARAGEM}},
                token=token16,
                id_anterior=c16_ini["id"],
            )
            res16 = self._enviar_ok(enviar, c16, h16)
            self.assertEqual(res16["resultType"], "complete")
            self.conferir_saida(
                res16,
                schemas[RESERVAR],
                {
                    "reserva": "res-0003",
                    "reservado": True,
                    "sala": GARAGEM,
                    "inicio": args_fusca["inicio"],
                    "fim": args_fusca["fim"],
                    "responsavel": "Jennifer",
                    "politica": "2026-11-01",
                    "motivo": None,
                },
            )

            # Validador 17: token adulterado -> -32602.
            c17, h17 = pedido_retry(
                args_garagem,
                chave_elicitacao=chave_elicitacao,
                resposta={"action": "accept", "content": {"sala": FUSCA}},
                token=adulterar_token(token13),
                id_anterior=c13["id"],
            )
            self._enviar_erro(enviar, -32602, c17, h17)

            # Validador 18: argumentos adulterados -> -32602.
            args_adulterados = {
                **argumentos(MIRANTE, local("13:00"), local("14:00")),
                "responsavel": "Biff",
            }
            c18, h18 = pedido_retry(
                args_adulterados,
                chave_elicitacao=chave_elicitacao,
                resposta={"action": "accept", "content": {"sala": FUSCA}},
                token=token13,
                id_anterior=c13["id"],
            )
            self._enviar_erro(enviar, -32602, c18, h18)

            # Validador 19: decline -> complete reservado: false.
            c19, h19 = pedido_retry(
                args_garagem,
                chave_elicitacao=chave_elicitacao,
                resposta={"action": "decline"},
                token=token13,
                id_anterior=c13["id"],
            )
            res19 = self._enviar_ok(enviar, c19, h19)
            self.assertEqual(res19["resultType"], "complete")
            self.conferir_recusado(res19, schemas[RESERVAR])

            # Validador 20: sala-mirante ocupada -> sem alternativas.
            args_mirante = {
                **argumentos(MIRANTE, local("11:00"), local("12:00")),
                "responsavel": "Doc",
            }
            res_mirante = self._enviar_ok(
                enviar, *pedido("tools/call", name=RESERVAR, arguments=args_mirante)
            )
            self.assertEqual(res_mirante["resultType"], "complete")
            self.assertIs(res_mirante["isError"], False)
            c20, h20 = pedido_cap(
                "tools/call",
                capabilities=CAP_FORM,
                name=RESERVAR,
                arguments={**args_mirante, "responsavel": "Marty"},
            )
            self.conferir_sem_alternativas(self._enviar_ok(enviar, c20, h20))

            # Novo token para retomada após reinício.
            c_ini, h_ini = pedido_cap(
                "tools/call",
                capabilities=CAP_FORM,
                traceparent=TRACE,
                name=RESERVAR,
                arguments=args_garagem,
            )
            chave_reinicio, token_reinicio = self.conferir_input_required(
                self._enviar_ok(enviar, c_ini, h_ini), [FUSCA, MIRANTE]
            )
            tokens_emitidos.append(token_reinicio)

        with servidor_http(self, porta_livre(), chave=chave_fixa) as (
            enviar,
            registros2,
        ):
            tools2 = self._enviar_ok(enviar, *pedido("tools/list"))["tools"]
            schemas2 = {tool["name"]: tool["outputSchema"] for tool in tools2}
            c_retomada, h_retomada = pedido_retry(
                args_garagem,
                chave_elicitacao=chave_reinicio,
                resposta={"action": "accept", "content": {"sala": MIRANTE}},
                token=token_reinicio,
                traceparent=TRACE,
                id_anterior=c_ini["id"],
            )
            res_retomada = self._enviar_ok(enviar, c_retomada, h_retomada)
            self.assertEqual(res_retomada["resultType"], "complete")
            self.conferir_saida(
                res_retomada,
                schemas2[RESERVAR],
                {
                    "reserva": "res-0003",
                    "reservado": True,
                    "sala": MIRANTE,
                    "inicio": args_garagem["inicio"],
                    "fim": args_garagem["fim"],
                    "responsavel": "Marty",
                    "politica": "2026-11-01",
                    "motivo": None,
                },
            )
            consulta = self._enviar_ok(
                enviar,
                *pedido(
                    "tools/call",
                    name=CONSULTAR,
                    arguments=argumentos(MIRANTE, local("14:00"), local("15:00")),
                ),
            )
            self.conferir_saida(
                consulta,
                schemas2[CONSULTAR],
                disponibilidade(
                    MIRANTE,
                    {
                        "id": "res-0003",
                        "sala": MIRANTE,
                        "inicio": args_garagem["inicio"],
                        "fim": args_garagem["fim"],
                        "responsavel": "Marty",
                    },
                ),
            )

        todos = registros1 + registros2
        self.assertTrue(todos)
        for registro in todos:
            texto = str(registro)
            self.assertNotIn(chave_fixa, texto)
            for token in tokens_emitidos:
                self.assertNotIn(token, texto)
            if registro.get("evento") == "chamada":
                self.assertTrue(
                    set(registro.keys()).issubset(
                        {"evento", "id", "method", "traceparent"}
                    ),
                    f"Campos inesperados no log: {registro}",
                )
