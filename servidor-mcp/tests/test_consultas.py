import json
from pathlib import Path
from unittest import TestCase

from jsonschema import Draft202012Validator
from test_transporte import ClienteMCP, pedido, porta_livre, servidor_http

RAIZ = Path(__file__).resolve().parents[2]
DADOS = RAIZ / "dados"
EXEMPLO = RAIZ / "exemplos/wire/01-tools-list.json"
URI = "politica://uso"
CONSULTAR = "consultar_disponibilidade"
RESERVAR = "reservar_sala"
AQUARIO = "sala-aquario"
GARAGEM = "sala-garagem"
JANELA = "Fora da janela de uso: a politica permite reservas entre 08:00 e 20:00"
DURACAO = "Duracao acima do limite: a politica permite no maximo 2 horas"
INTERVALO = "Intervalo invalido: fim deve ser posterior a inicio"


def local(hora, data="2026-11-03"):
    return f"{data}T{hora}-03:00"


def argumentos(sala, inicio, fim):
    return {"sala": sala, "inicio": inicio, "fim": fim}


def operacoes(args):
    return [(CONSULTAR, args), (RESERVAR, {**args, "responsavel": "Doc"})]


def disponibilidade(sala, *reservas):
    conflitos = [
        {k: r[k] for k in ("id", "inicio", "fim", "responsavel")} for r in reservas
    ]
    return {"sala": sala, "livre": not conflitos, "conflitos": conflitos}


class Politica(TestCase):
    def test_horarios(self):
        from consultas import validar_intervalo
        from dominio import carregar_dados

        dados = carregar_dados(DADOS)
        for inicio, fim, esperado in [
            ("2001-11-03T08:00-03:00", "2001-11-03T10:00-03:00", ("08:00", "10:00")),
            ("2001-11-03T18:00-03:00", "2001-11-03T20:00-03:00", ("18:00", "20:00")),
            ("2001-11-03T11:00Z", "2001-11-03T13:00Z", ("08:00", "10:00")),
            ("2001-11-03T23:00+11:00", "2001-11-04T00:00+11:00", ("09:00", "10:00")),
        ]:
            with self.subTest(inicio=inicio, fim=fim):
                par = validar_intervalo(dados, AQUARIO, inicio, fim)
                self.assertEqual(
                    [instante.isoformat() for instante in par],
                    [local(h + ":00", "2001-11-03") for h in esperado],
                )

    def test_sobreposicao(self):
        from consultas import buscar_conflitos, validar_intervalo
        from dominio import carregar_dados

        dados = carregar_dados(DADOS)
        primeira = dados.reservas[0]

        def conflitos(inicio, fim):
            par = validar_intervalo(dados, GARAGEM, local(inicio), local(fim))
            return buscar_conflitos(dados, GARAGEM, *par)

        self.assertEqual(conflitos("13:00", "14:00"), [])
        self.assertEqual(conflitos("15:00", "16:00"), [])
        self.assertEqual(conflitos("13:30", "15:30"), [primeira])
        segunda = {
            "id": "res-0003",
            "responsavel": "Doc",
            **argumentos(GARAGEM, local("15:00"), local("16:00")),
        }
        dados.reservas.append(segunda)
        self.assertEqual(conflitos("13:30", "15:30"), [primeira, segunda])


class Contrato(ClienteMCP):
    def conferir_saida(self, resultado, schema, esperado):
        self.assertIs(resultado["isError"], False)
        (bloco,) = resultado["content"]
        self.assertEqual(bloco["type"], "text")
        saida = resultado["structuredContent"]
        self.assertEqual(json.loads(bloco["text"]), saida)
        Draft202012Validator(schema).validate(saida)
        self.assertEqual(saida, esperado)

    def conferir_politica(self, resultado):
        (recurso,) = resultado["contents"]
        self.assertEqual(recurso["uri"], URI)
        self.assertEqual(recurso["mimeType"], "text/markdown")
        texto = recurso["text"]
        self.assertTrue(texto.startswith("versao: 2026-11-01\n"))
        self.assertTrue(texto.endswith("\n"))
        self.assertEqual(texto.encode(), (DADOS / "politica-de-uso.md").read_bytes())


class Consultas(Contrato):
    def setUp(self):
        from consultas import registrar_consultas
        from dominio import carregar_dados
        from transporte import Registro

        self.dados = carregar_dados(DADOS)
        registro = Registro()
        registrar_consultas(registro, self.dados)
        self.abrir(registro)

    def tearDown(self):
        from dominio import carregar_dados

        self.assertEqual(self.dados, carregar_dados(DADOS))
        self.assertEqual(self.dados.proximo_id(), "res-0003")

    def ferramentas(self):
        tools = self.sucesso(*pedido("tools/list"))["tools"]
        self.assertEqual(len(tools), 3)
        return {tool["name"]: tool for tool in tools}

    def test_descoberta(self):
        exemplo = json.loads(EXEMPLO.read_bytes())["response"]["body"]["result"]
        tools = self.ferramentas()
        self.assertCountEqual(tools, [t["name"] for t in exemplo["tools"]])
        for tool in exemplo["tools"]:
            for campo in ("inputSchema", "outputSchema"):
                with self.subTest(nome=tool["name"], campo=campo):
                    schema = tools[tool["name"]][campo]
                    Draft202012Validator.check_schema(schema)
                    self.assertEqual(schema["type"], "object")
                    self.assertEqual(schema, tool[campo])

    def test_catalogo(self):
        schema = self.ferramentas()["listar_salas"]["outputSchema"]
        salas = json.loads((DADOS / "salas.json").read_bytes())
        self.assertEqual(len(salas), 5)
        for params in ({"arguments": {}}, {}, {"arguments": {"extra": 1}}):
            resultado = self.sucesso(
                *pedido("tools/call", name="listar_salas", **params)
            )
            self.conferir_saida(resultado, schema, {"salas": salas})

    def test_politica(self):
        (recurso,) = self.sucesso(*pedido("resources/list"))["resources"]
        self.assertEqual(recurso["uri"], URI)
        self.assertEqual(recurso["mimeType"], "text/markdown")
        self.conferir_politica(self.sucesso(*pedido("resources/read", uri=URI)))
        for uri in ("politica://inexistente", "politica://uso/"):
            erro = self.erro(-32602, *pedido("resources/read", uri=uri))
            self.assertNotIn("contents", erro)

    def test_disponibilidade(self):
        schema = self.ferramentas()[CONSULTAR]["outputSchema"]
        marty = self.dados.reservas[0]
        for sala, inicio, fim, conflitos in [
            (GARAGEM, "2026-11-03T17:00Z", "2026-11-03T18:00Z", [marty]),
            (GARAGEM, local("14:30"), local("15:30"), [marty]),
            (GARAGEM, local("15:00"), local("16:00"), []),
            ("sala-fusca", local("14:00"), local("15:00"), []),
            (AQUARIO, local("08:00", "2001-01-01"), local("10:00", "2001-01-01"), []),
        ]:
            with self.subTest(sala=sala, inicio=inicio):
                args = argumentos(sala, inicio, fim)
                resultado = self.sucesso(
                    *pedido("tools/call", name=CONSULTAR, arguments=args)
                )
                self.conferir_saida(
                    resultado, schema, disponibilidade(sala, *conflitos)
                )

    def test_argumentos(self):
        for nome, args in operacoes(
            argumentos(AQUARIO, local("09:00"), local("10:00"))
        ):
            for campo in args:
                invalido = args.copy()
                del invalido[campo]
                for valor in (..., 42, None):
                    with self.subTest(nome=nome, campo=campo, valor=valor):
                        if valor is not ...:
                            invalido[campo] = valor
                        self.erro(
                            -32602, *pedido("tools/call", name=nome, arguments=invalido)
                        )
            for campo in ("inicio", "fim"):
                for valor in (
                    "2026-02-30T09:00Z",
                    "2026-11-03T09:00",
                    "0001-01-01T00:00Z",
                ):
                    with self.subTest(nome=nome, campo=campo, valor=valor):
                        invalido = {**args, campo: valor}
                        self.erro(
                            -32602, *pedido("tools/call", name=nome, arguments=invalido)
                        )

    def conferir_erro(self, nome, args, mensagem):
        resultado = self.sucesso(*pedido("tools/call", name=nome, arguments=args))
        self.assertIs(resultado["isError"], True)
        self.assertNotIn("structuredContent", resultado)
        self.assertEqual(resultado["content"], [{"type": "text", "text": mensagem}])
        self.assertNotIn("inputRequests", resultado)
        self.assertNotIn("requestState", resultado)

    def test_erros_politica(self):
        for sala, inicio, fim, erro in [
            (AQUARIO, local("07:00"), local("08:00"), JANELA),
            (AQUARIO, local("19:00"), local("20:00:01"), JANELA),
            (AQUARIO, local("19:00"), local("20:00:00.000001"), JANELA),
            (AQUARIO, local("07:00"), local("12:00"), JANELA),
            (AQUARIO, local("19:00"), local("08:00", "2026-11-04"), JANELA),
            (AQUARIO, local("09:00"), local("12:00"), DURACAO),
            (AQUARIO, local("09:00"), local("11:00:01"), DURACAO),
            (AQUARIO, local("09:00"), local("11:00:00.000001"), DURACAO),
            (AQUARIO, local("10:00"), local("09:00"), INTERVALO),
            (AQUARIO, local("10:00"), local("10:00"), INTERVALO),
            (AQUARIO, local("07:00"), local("06:00"), INTERVALO),
            (
                "sala-delorean",
                local("09:00"),
                local("10:00"),
                "Sala inexistente: sala-delorean",
            ),
            ("sala-X", "sem data", "?", "Sala inexistente: sala-X"),
        ]:
            for nome, args in operacoes(argumentos(sala, inicio, fim)):
                with self.subTest(nome=nome, args=args):
                    self.conferir_erro(nome, args, erro)

    def test_reserva_indisponivel(self):
        schema = self.ferramentas()[CONSULTAR]["outputSchema"]
        for sala, conflitos in [(AQUARIO, []), (GARAGEM, [self.dados.reservas[0]])]:
            args = argumentos(sala, local("14:00"), local("15:00"))
            self.conferir_erro(
                RESERVAR, {**args, "responsavel": "Doc"}, "Reserva ainda indisponivel"
            )
            resultado = self.sucesso(
                *pedido("tools/call", name=CONSULTAR, arguments=args)
            )
            self.conferir_saida(resultado, schema, disponibilidade(sala, *conflitos))


class Processo(Contrato):
    def test_processo(self):
        from dominio import carregar_dados

        dados = carregar_dados(DADOS)
        with servidor_http(self, porta_livre()) as (enviar, _):

            def executar(metodo, **params):
                corpo, headers = pedido(metodo, **params)
                status, resposta = enviar(corpo, headers)
                self.assertEqual(status, 200)
                self.assertEqual(resposta["id"], corpo["id"])
                self.assertEqual(resposta["result"]["resultType"], "complete")
                return resposta["result"]

            tools = executar("tools/list")["tools"]
            self.assertCountEqual(
                [t["name"] for t in tools], ["listar_salas", CONSULTAR, RESERVAR]
            )
            schemas = {t["name"]: t["outputSchema"] for t in tools}
            catalogo = executar("tools/call", name="listar_salas", arguments={})
            self.conferir_saida(
                catalogo, schemas["listar_salas"], {"salas": dados.salas}
            )
            for reserva in dados.reservas:
                args = {k: reserva[k] for k in ("sala", "inicio", "fim")}
                resultado = executar("tools/call", name=CONSULTAR, arguments=args)
                self.conferir_saida(
                    resultado,
                    schemas[CONSULTAR],
                    disponibilidade(args["sala"], reserva),
                )
            self.conferir_politica(executar("resources/read", uri=URI))
