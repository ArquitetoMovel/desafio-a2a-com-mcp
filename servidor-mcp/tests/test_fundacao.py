import io
import json
import os
import secrets
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import servidor
from dominio import carregar_dados

PROJETO = Path(servidor.__file__).resolve().parent
DADOS = PROJETO.parent / "dados"
POLITICA = "politica-de-uso.md"


class FundacaoMCP(TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name).resolve()
        self.chave = secrets.token_hex(32)

    def copiar_servidor(self, raiz):
        destino = raiz / "servidor-mcp"
        destino.mkdir()
        for modulo in PROJETO.glob("*.py"):
            shutil.copy(modulo, destino)
        return destino

    def iniciar(self, evento, pasta=PROJETO, **ambiente):
        processo = subprocess.run(
            [sys.executable, "-m", "servidor"],
            cwd=pasta,
            env=ambiente,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        chave = ambiente.get("REQUEST_STATE_SECRET")
        if chave:
            self.assertFalse(
                chave in processo.stdout + processo.stderr, "Chave exposta"
            )
        self.assertEqual(processo.stdout, "")
        self.assertEqual(len(processo.stderr.splitlines()), 1)
        registro = json.loads(processo.stderr)
        self.assertEqual(registro["evento"], evento)
        self.assertEqual(processo.returncode == 0, evento == "pronto")
        return registro

    def test_chave(self):
        for chave in (self.chave, secrets.token_hex(48).upper()):
            with patch.dict(os.environ, REQUEST_STATE_SECRET=chave, clear=True):
                config = servidor.configurar()
                self.assertTrue(config.chave == bytes.fromhex(chave))
                self.assertFalse(chave.lower() in repr(config).lower())
                self.assertFalse(repr(config.chave) in repr(config))

    def test_chave_invalida(self):
        for pasta, ambiente in [
            (PROJETO, {}),
            (PROJETO, {"REQUEST_STATE_SECRET": ""}),
            (self.copiar_servidor(self.raiz), {}),
        ]:
            erro = self.iniciar("erro", pasta, **ambiente)
            self.assertRegex(erro["mensagem"], r"REQUEST_STATE_SECRET.*obrigat")
            self.assertNotIn("dados/", erro["mensagem"])

        for caso, chave in {
            "curta": secrets.token_hex(31),
            "caractere": "g" + self.chave[1:],
            "espaço": self.chave[:2] + "  " + self.chave[2:],
            "ímpar": self.chave + "0",
        }.items():
            with self.subTest(caso=caso):
                erro = self.iniciar("erro", REQUEST_STATE_SECRET=chave)
                mensagem = erro["mensagem"]
                self.assertIn("REQUEST_STATE_SECRET", mensagem)
                self.assertIn("hexadecimal", mensagem.lower())
                self.assertRegex(mensagem, r"par|dupla")
                self.assertIn("32 bytes", mensagem)
                self.assertNotIn("dados/", mensagem)

    def test_dados(self):
        anterior = Path.cwd()
        os.chdir(self.raiz)
        self.addCleanup(os.chdir, anterior)
        salas = json.loads((DADOS / "salas.json").read_bytes())
        reservas = json.loads((DADOS / "reservas.json").read_bytes())
        texto = (DADOS / POLITICA).read_text(encoding="utf-8")
        with patch.dict(os.environ, REQUEST_STATE_SECRET=self.chave, clear=True):
            _, dados = servidor.inicializar()
            self.assertEqual(len(dados.salas), 5)
            self.assertEqual(len(dados.reservas), 2)
            self.assertEqual(dados.salas, salas)
            self.assertEqual(dados.reservas, reservas)
            self.assertEqual(dados.politica, texto)
            self.assertEqual(dados.versao, "2026-11-01")
            dados.reservas.clear()
            dados.proximo_id()
            _, novos = servidor.inicializar()
            self.assertEqual(novos.reservas, reservas)
            self.assertEqual(novos.proximo_id(), "res-0003")

            copia = shutil.copytree(DADOS, self.raiz / "dados")
            alterado = texto.replace("2026-11-01", "2027-01-15", 1)
            (copia / POLITICA).write_text(alterado, encoding="utf-8")
            _, outros = servidor.inicializar(copia)
            self.assertEqual(outros.versao, "2027-01-15")
            self.assertEqual(outros.politica, alterado)

    def test_sequencia(self):
        copia = shutil.copytree(DADOS, self.raiz / "dados")
        arquivo = copia / "reservas.json"
        reservas = json.loads(arquivo.read_bytes())
        reservas[0]["id"] = "res-0018"
        arquivo.write_text(json.dumps(reservas), encoding="utf-8")
        for pasta, esperado in [
            (DADOS, ["res-0003", "res-0004"]),
            (copia, ["res-0019", "res-0020"]),
        ]:
            dados = carregar_dados(pasta)
            self.assertEqual([dados.proximo_id(), dados.proximo_id()], esperado)
            self.assertEqual(
                dados.reservas, json.loads((pasta / "reservas.json").read_bytes())
            )

    def test_erro_de_carga(self):
        ausente = "ausente|inexistente|encontrado|no such file|leitura"
        for arquivo, conteudo, motivo in [
            ("salas.json", None, ausente),
            ("reservas.json", None, ausente),
            (POLITICA, None, ausente),
            ("salas.json", "diretório", "diretório|directory|leitura"),
            ("salas.json", b"[", "json|expecting"),
            ("reservas.json", b"[", "json|expecting"),
            (POLITICA, b"\xff", "utf-8|decode"),
            (POLITICA, b"\nversao: 2026-11-01", "vers[aã]o"),
        ]:
            with (
                self.subTest(arquivo=arquivo, motivo=motivo),
                TemporaryDirectory(dir=self.raiz) as temp,
            ):
                pasta = shutil.copytree(DADOS, Path(temp) / "dados")
                projeto = self.copiar_servidor(Path(temp))
                alvo = pasta / arquivo
                alvo.unlink()
                if conteudo == "diretório":
                    alvo.mkdir()
                elif conteudo is not None:
                    alvo.write_bytes(conteudo)
                erro = self.iniciar("erro", projeto, REQUEST_STATE_SECRET=self.chave)
                mensagem = erro["mensagem"]
                self.assertIn(str(alvo), mensagem)
                self.assertRegex(mensagem.replace(str(alvo), "").lower(), motivo)

    def test_boot_mcp(self):
        from test_transporte import pedido, porta_livre, servidor_http

        for porta in (None, porta_livre()):
            with self.subTest(porta=porta), servidor_http(self, porta) as (enviar, _):
                corpo, headers = pedido("tools/list")
                status, resposta = enviar(corpo, headers)
                self.assertEqual(status, 200)
                self.assertEqual(resposta["id"], corpo["id"])
                self.assertEqual(resposta["result"]["resultType"], "complete")

    def test_porta_invalida(self):
        for porta in ("0", "65536", "texto"):
            with self.subTest(porta=porta):
                erro = self.iniciar(
                    "erro", MCP_PORT=porta, REQUEST_STATE_SECRET=self.chave
                )
                self.assertRegex(erro["mensagem"], r"MCP_PORT.*\b1\b.*65535")
        for porta in ("1", "65535"):
            with patch.dict(
                os.environ, REQUEST_STATE_SECRET=self.chave, MCP_PORT=porta, clear=True
            ):
                self.assertEqual(servidor.configurar().porta, int(porta))

    def test_log(self):
        saida, log = io.StringIO(), io.StringIO()
        campos = {"method": "tools/list", "id": 42, "traceparent": "teste"}
        with redirect_stdout(saida), redirect_stderr(log):
            servidor.registrar("chamada", **campos)
        self.assertEqual(saida.getvalue(), "")
        self.assertEqual(len(log.getvalue().splitlines()), 1)
        self.assertEqual(json.loads(log.getvalue()), {"evento": "chamada", **campos})
