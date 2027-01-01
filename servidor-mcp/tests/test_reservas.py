import json
from unittest import TestCase

from mcp import types
from test_consultas import (
    AQUARIO,
    CONSULTAR,
    DADOS,
    DURACAO,
    GARAGEM,
    INTERVALO,
    JANELA,
    RAIZ,
    RESERVAR,
    Contrato,
    argumentos,
    disponibilidade,
    local,
)
from test_transporte import (
    CAPACIDADES,
    TRACE,
    VERSAO,
    ClienteMCP,
    pedido,
    porta_livre,
    servidor_http,
)

EXEMPLO_LIVRE = RAIZ / "exemplos/wire/02-tools-call-livre.json"
FUSCA = "sala-fusca"
PORAO = "sala-porao"
INDISPONIVEL = "Reserva ainda indisponivel"


class Dominio(TestCase):
    def test_criar_reserva(self):
        from consultas import ReservaOut
        from dominio import carregar_dados
        from reservas import criar_reserva

        base = carregar_dados(DADOS)
        copia = carregar_dados(DADOS)
        copia.versao = "2099-01-01"
        pedidos = [
            (AQUARIO, local("09:00:00"), local("10:00:00"), "Doc"),
            (
                FUSCA,
                "2026-11-03T11:00:00Z",
                "2026-11-03T13:00:00Z",
                "Marty",
            ),
        ]

        for dados in (carregar_dados(DADOS), copia):
            with self.subTest(versao=dados.versao):
                for esperado_id, (sala, inicio, fim, responsavel) in zip(
                    ("res-0003", "res-0004"), pedidos
                ):
                    saida = criar_reserva(dados, sala, inicio, fim, responsavel)
                    self.assertIsInstance(saida, ReservaOut)
                    self.assertEqual(
                        saida.model_dump(),
                        {
                            "reserva": esperado_id,
                            "reservado": True,
                            "sala": sala,
                            "inicio": inicio,
                            "fim": fim,
                            "responsavel": responsavel,
                            "politica": dados.versao,
                            "motivo": None,
                        },
                    )
                    self.assertEqual(
                        dados.reservas[-1],
                        {
                            "id": esperado_id,
                            "sala": sala,
                            "inicio": inicio,
                            "fim": fim,
                            "responsavel": responsavel,
                        },
                    )
                self.assertEqual(dados.salas, base.salas)
                self.assertEqual(dados.reservas[: len(base.reservas)], base.reservas)
                self.assertEqual(len(dados.reservas), len(base.reservas) + 2)
                self.assertEqual(dados.proximo_id(), "res-0005")


class Gancho(ClienteMCP):
    def test_gancho_conflito(self):
        from consultas import ReservarSala, registrar_consultas
        from dominio import carregar_dados
        from reservas import registrar_reservas
        from transporte import Registro

        base = carregar_dados(DADOS)
        dados = carregar_dados(DADOS)
        chamadas = []
        resposta_gancho = types.CallToolResult(
            content=[types.TextContent(text="Conflito tratado pelo gancho")],
            is_error=True,
        )

        async def capturar(ctx, params, req, inicio, fim, conflitos):
            chamadas.append((ctx, params, req, inicio, fim, conflitos))
            return resposta_gancho

        registro = Registro()
        registrar_consultas(registro, dados)
        registrar_reservas(registro, dados, ao_conflitar=capturar)
        self.abrir(registro)

        args = {
            **argumentos(GARAGEM, local("14:00"), local("15:00")),
            "responsavel": "Doc",
        }
        corpo, headers = pedido("tools/call", name=RESERVAR, arguments=args)
        corpo["params"]["_meta"].update(
            {CAPACIDADES: {"elicitation": {"form": {}}}, "traceparent": TRACE}
        )

        resultado = self.sucesso(corpo, headers)
        self.assertIs(resultado["isError"], True)
        self.assertNotIn("structuredContent", resultado)
        self.assertEqual(
            resultado["content"],
            [{"type": "text", "text": "Conflito tratado pelo gancho"}],
        )

        self.assertEqual(len(chamadas), 1)
        ctx, params, req, inicio, fim, conflitos = chamadas[0]
        self.assertEqual(ctx.protocol_version, VERSAO)
        self.assertEqual(ctx.request_id, corpo["id"])
        self.assertEqual(ctx.params["_meta"], corpo["params"]["_meta"])
        self.assertEqual(
            ctx.params["_meta"][CAPACIDADES], {"elicitation": {"form": {}}}
        )
        self.assertEqual(ctx.params["_meta"]["traceparent"], TRACE)
        self.assertEqual(params.name, RESERVAR)
        self.assertEqual(params.arguments, args)
        self.assertIsInstance(req, ReservarSala)
        self.assertEqual(req.model_dump(), args)
        self.assertEqual(
            [instante.isoformat() for instante in (inicio, fim)],
            [local("14:00:00"), local("15:00:00")],
        )
        self.assertEqual(conflitos, [dados.reservas[0]])
        self.assertEqual(dados, base)
        self.assertEqual(dados.proximo_id(), "res-0003")


class Reservas(Contrato):
    def setUp(self):
        from consultas import registrar_consultas
        from dominio import carregar_dados
        from reservas import registrar_reservas
        from transporte import Registro

        self.dados = carregar_dados(DADOS)
        registro = Registro()
        registrar_consultas(registro, self.dados)
        registrar_reservas(registro, self.dados)
        self.abrir(registro)

    def ferramentas(self):
        tools = self.sucesso(*pedido("tools/list"))["tools"]
        self.assertEqual(len(tools), 3)
        return {tool["name"]: tool for tool in tools}

    def conferir_erro(self, args, mensagem):
        resultado = self.sucesso(*pedido("tools/call", name=RESERVAR, arguments=args))
        self.assertIs(resultado["isError"], True)
        self.assertNotIn("structuredContent", resultado)
        self.assertEqual(resultado["content"], [{"type": "text", "text": mensagem}])
        self.assertNotIn("inputRequests", resultado)
        self.assertNotIn("requestState", resultado)

    def conferir_reserva(self, resultado, schema, reserva_id, args):
        self.conferir_saida(
            resultado,
            schema,
            {
                "reserva": reserva_id,
                "reservado": True,
                "sala": args["sala"],
                "inicio": args["inicio"],
                "fim": args["fim"],
                "responsavel": args["responsavel"],
                "politica": self.dados.versao,
                "motivo": None,
            },
        )

    def test_reserva_livre(self):
        exemplo = json.loads(EXEMPLO_LIVRE.read_bytes())
        args = exemplo["request"]["body"]["params"]["arguments"]
        esperado = exemplo["response"]["body"]["result"]["structuredContent"]
        schema = self.ferramentas()[RESERVAR]["outputSchema"]
        resultado = self.sucesso(*pedido("tools/call", name=RESERVAR, arguments=args))
        self.conferir_saida(resultado, schema, esperado)
        self.assertEqual(self.dados.reservas[-1], {"id": "res-0003", **args})

    def test_sequencia_e_visibilidade(self):
        schemas = {
            nome: tool["outputSchema"] for nome, tool in self.ferramentas().items()
        }
        primeira = {
            **argumentos(AQUARIO, local("09:00"), local("10:00")),
            "responsavel": "Doc",
        }
        segunda = {
            **argumentos(PORAO, local("11:00"), local("12:00")),
            "responsavel": "Marty",
        }

        for reserva_id, args in (("res-0003", primeira), ("res-0004", segunda)):
            resultado = self.sucesso(
                *pedido("tools/call", name=RESERVAR, arguments=args)
            )
            self.conferir_reserva(resultado, schemas[RESERVAR], reserva_id, args)

        for args, reserva in (
            (primeira, self.dados.reservas[-2]),
            (segunda, self.dados.reservas[-1]),
        ):
            consulta_args = argumentos(args["sala"], args["inicio"], args["fim"])
            consulta = self.sucesso(
                *pedido("tools/call", name=CONSULTAR, arguments=consulta_args)
            )
            self.conferir_saida(
                consulta, schemas[CONSULTAR], disponibilidade(args["sala"], reserva)
            )

        sobreposta = {
            **argumentos(AQUARIO, local("09:30"), local("10:30")),
            "responsavel": "Biff",
        }
        self.conferir_erro(sobreposta, INDISPONIVEL)
        self.assertEqual(len(self.dados.reservas), 4)
        self.assertEqual(self.dados.proximo_id(), "res-0005")

    def test_bordas_e_adjacencias(self):
        schemas = {
            nome: tool["outputSchema"] for nome, tool in self.ferramentas().items()
        }
        casos = [
            ("res-0003", GARAGEM, local("13:00"), local("14:00")),
            ("res-0004", GARAGEM, local("15:00"), local("16:00")),
            (
                "res-0005",
                AQUARIO,
                local("08:00", "2001-11-03"),
                local("10:00", "2001-11-03"),
            ),
            (
                "res-0006",
                AQUARIO,
                local("18:00", "2001-11-03"),
                local("20:00", "2001-11-03"),
            ),
            (
                "res-0007",
                FUSCA,
                "2026-11-03T11:00:00Z",
                "2026-11-03T13:00:00Z",
            ),
        ]
        for reserva_id, sala, inicio, fim in casos:
            with self.subTest(reserva_id=reserva_id, sala=sala, inicio=inicio):
                args = {**argumentos(sala, inicio, fim), "responsavel": "Doc"}
                resultado = self.sucesso(
                    *pedido("tools/call", name=RESERVAR, arguments=args)
                )
                self.conferir_reserva(resultado, schemas[RESERVAR], reserva_id, args)

        consulta = self.sucesso(
            *pedido(
                "tools/call",
                name=CONSULTAR,
                arguments=argumentos(FUSCA, local("08:30"), local("09:30")),
            )
        )
        self.conferir_saida(
            consulta,
            schemas[CONSULTAR],
            disponibilidade(FUSCA, self.dados.reservas[-1]),
        )
        self.assertEqual(self.dados.proximo_id(), "res-0008")

    def test_sala_inexistente(self):
        from dominio import carregar_dados

        base = carregar_dados(DADOS)
        for sala, inicio, fim, responsavel in [
            ("sala-delorean", local("09:00"), local("10:00"), "Validador"),
            ("sala-X", "sem data", "?", "Doc"),
        ]:
            with self.subTest(sala=sala):
                args = {**argumentos(sala, inicio, fim), "responsavel": responsavel}
                self.conferir_erro(args, f"Sala inexistente: {sala}")
        self.assertEqual(self.dados, base)
        self.assertEqual(self.dados.proximo_id(), "res-0003")

    def test_erros_politica_reserva(self):
        from dominio import carregar_dados

        base = carregar_dados(DADOS)
        for inicio, fim, mensagem in [
            (local("07:00"), local("08:00"), JANELA),
            (local("19:00"), local("20:00:01"), JANELA),
            (local("19:00"), local("08:00", "2026-11-04"), JANELA),
            (local("09:00"), local("12:00"), DURACAO),
            (local("09:00"), local("11:00:01"), DURACAO),
            (local("10:00"), local("09:00"), INTERVALO),
            (local("10:00"), local("10:00"), INTERVALO),
        ]:
            with self.subTest(inicio=inicio, fim=fim):
                args = {**argumentos(AQUARIO, inicio, fim), "responsavel": "Doc"}
                self.conferir_erro(args, mensagem)
        self.assertEqual(self.dados, base)
        self.assertEqual(self.dados.proximo_id(), "res-0003")

    def test_argumentos_reserva(self):
        from dominio import carregar_dados

        base = carregar_dados(DADOS)
        args = {
            **argumentos(AQUARIO, local("09:00"), local("10:00")),
            "responsavel": "Doc",
        }
        for campo in args:
            for valor in (..., 42, True, False, None):
                with self.subTest(campo=campo, valor=valor):
                    invalido = args.copy()
                    if valor is ...:
                        del invalido[campo]
                    else:
                        invalido[campo] = valor
                    self.erro(
                        -32602, *pedido("tools/call", name=RESERVAR, arguments=invalido)
                    )
        for valor in ("", "   "):
            with self.subTest(campo="responsavel", valor=valor):
                invalido = {**args, "responsavel": valor}
                self.erro(
                    -32602, *pedido("tools/call", name=RESERVAR, arguments=invalido)
                )
        for campo in ("inicio", "fim"):
            for valor in (
                "2026-02-30T09:00Z",
                "sem data",
                "2026-11-03T09:00",
                "0001-01-01T00:00Z",
                "2026-11-03T09:00+01:60",
            ):
                with self.subTest(campo=campo, valor=valor):
                    invalido = {**args, campo: valor}
                    self.erro(
                        -32602, *pedido("tools/call", name=RESERVAR, arguments=invalido)
                    )
        self.assertEqual(self.dados, base)
        self.assertEqual(self.dados.proximo_id(), "res-0003")

    def test_conflito_padrao_f04(self):
        from dominio import carregar_dados

        base = carregar_dados(DADOS)
        for inicio, fim in [
            (local("14:00"), local("15:00")),
            (local("14:30"), local("15:30")),
        ]:
            with self.subTest(inicio=inicio, fim=fim):
                args = {**argumentos(GARAGEM, inicio, fim), "responsavel": "Doc"}
                self.conferir_erro(args, INDISPONIVEL)
        self.assertEqual(self.dados, base)
        self.assertEqual(self.dados.proximo_id(), "res-0003")


class Processo(Contrato):
    def _executar(self, enviar, metodo, **params):
        corpo, headers = pedido(metodo, **params)
        status, resposta = enviar(corpo, headers)
        self.assertEqual(status, 200)
        self.assertEqual(resposta["id"], corpo["id"])
        self.assertEqual(resposta["result"]["resultType"], "complete")
        return resposta["result"]

    def _conferir_erro(self, resultado, mensagem):
        self.assertIs(resultado["isError"], True)
        self.assertNotIn("structuredContent", resultado)
        self.assertEqual(resultado["content"], [{"type": "text", "text": mensagem}])
        self.assertNotIn("inputRequests", resultado)
        self.assertNotIn("requestState", resultado)

    def test_processo_reserva(self):
        args_aquario = {
            **argumentos(AQUARIO, local("09:00"), local("10:00")),
            "responsavel": "Doc",
        }
        esperado_reserva = {
            "reserva": "res-0003",
            "reservado": True,
            "sala": AQUARIO,
            "inicio": args_aquario["inicio"],
            "fim": args_aquario["fim"],
            "responsavel": "Doc",
            "politica": "2026-11-01",
            "motivo": None,
        }
        consulta_aquario = argumentos(AQUARIO, local("09:00"), local("10:00"))

        with servidor_http(self, porta_livre()) as (enviar, _):
            tools = self._executar(enviar, "tools/list")["tools"]
            self.assertEqual(
                [tool["name"] for tool in tools], ["listar_salas", CONSULTAR, RESERVAR]
            )
            schemas = {tool["name"]: tool["outputSchema"] for tool in tools}

            delorean = self._executar(
                enviar,
                "tools/call",
                name=RESERVAR,
                arguments={
                    **argumentos("sala-delorean", local("09:00"), local("10:00")),
                    "responsavel": "Validador",
                },
            )
            self._conferir_erro(delorean, "Sala inexistente: sala-delorean")

            confirmada = self._executar(
                enviar, "tools/call", name=RESERVAR, arguments=args_aquario
            )
            self.conferir_saida(confirmada, schemas[RESERVAR], esperado_reserva)

            consulta = self._executar(
                enviar, "tools/call", name=CONSULTAR, arguments=consulta_aquario
            )
            self.conferir_saida(
                consulta,
                schemas[CONSULTAR],
                disponibilidade(AQUARIO, {"id": "res-0003", **args_aquario}),
            )

            corpo_sobreposta, headers_sobreposta = pedido(
                "tools/call",
                name=RESERVAR,
                arguments={
                    **argumentos(AQUARIO, local("09:30"), local("10:30")),
                    "responsavel": "Biff",
                },
            )
            status, resposta_sobreposta = enviar(corpo_sobreposta, headers_sobreposta)
            self.assertEqual(status, 400)
            self.assertEqual(resposta_sobreposta["jsonrpc"], "2.0")
            self.assertEqual(resposta_sobreposta["id"], corpo_sobreposta["id"])
            self.assertNotIn("result", resposta_sobreposta)
            erro = resposta_sobreposta["error"]
            self.assertEqual(erro["code"], -32021)
            self.assertIsInstance(erro["message"], str)
            self.assertTrue(erro["message"].strip())
            self.assertEqual(
                erro["data"], {"requiredCapabilities": {"elicitation": {"form": {}}}}
            )

        with servidor_http(self, porta_livre()) as (enviar, _):
            tools = self._executar(enviar, "tools/list")["tools"]
            schemas = {tool["name"]: tool["outputSchema"] for tool in tools}

            consulta = self._executar(
                enviar, "tools/call", name=CONSULTAR, arguments=consulta_aquario
            )
            self.conferir_saida(consulta, schemas[CONSULTAR], disponibilidade(AQUARIO))

            recriada = self._executar(
                enviar, "tools/call", name=RESERVAR, arguments=args_aquario
            )
            self.conferir_saida(recriada, schemas[RESERVAR], esperado_reserva)
