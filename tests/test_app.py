import importlib
import os
import tempfile
import unittest


class SistemaAcademicoWebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        os.environ["DB_ENGINE"] = "sqlite"
        os.environ["SQLITE_PATH"] = os.path.join(
            cls.tempdir.name, "sistema_academico_teste.sqlite3"
        )

        cls.db = importlib.import_module("db")
        cls.app_module = importlib.import_module("app")
        cls.app_module.app.config.update(TESTING=True)

    @classmethod
    def tearDownClass(cls):
        cls.tempdir.cleanup()

    def setUp(self):
        if os.path.exists(self.db.SQLITE_PATH):
            os.remove(self.db.SQLITE_PATH)
        self.db._engine = None
        self.client = self.app_module.app.test_client()
        self.client.get("/")

    def test_abre_painel_inicial(self):
        resposta = self.client.get("/")

        self.assertEqual(resposta.status_code, 200)
        self.assertIn("Gestao academica", resposta.get_data(as_text=True))

        for rota in ("/alunos", "/professores", "/disciplinas", "/matriculas"):
            with self.subTest(rota=rota):
                self.assertEqual(self.client.get(rota).status_code, 200)

    def test_cadastra_e_pesquisa_aluno(self):
        resposta = self.client.post(
            "/alunos",
            data={
                "nome": "Joao Teste",
                "cpf": "123.123.123-10",
                "matricula": "TST001",
                "curso": "Engenharia de Software",
            },
            follow_redirects=True,
        )

        self.assertIn("Aluno cadastrado com sucesso.", resposta.get_data(as_text=True))

        pesquisa = self.client.get("/alunos?pesquisa=joao")
        self.assertIn("Joao Teste", pesquisa.get_data(as_text=True))

    def test_recusa_carga_horaria_invalida(self):
        resposta = self.client.post(
            "/disciplinas",
            data={
                "nome": "Disciplina Teste",
                "codigo": "TST101",
                "carga_horaria": "0",
                "professor_id": "",
            },
            follow_redirects=True,
        )

        self.assertIn("deve ser maior que zero", resposta.get_data(as_text=True))

    def test_remocao_logica_de_aluno_aparece_no_relatorio(self):
        aluno = self.db.fetch_one(
            "SELECT id FROM alunos WHERE matricula = %s", ("2026001",)
        )

        resposta = self.client.post(
            f"/alunos/{aluno['id']}/excluir", follow_redirects=True
        )
        self.assertIn("Aluno removido da interface", resposta.get_data(as_text=True))

        lista = self.client.get("/alunos")
        self.assertNotIn("Felipe Santos", lista.get_data(as_text=True))

        dados = self.app_module.get_dados_relatorio_banco()
        aluno_removido = next(
            aluno
            for aluno in dados["alunos"]
            if aluno["matricula"] == "2026001"
        )
        self.assertEqual(aluno_removido["status"], "removido")


if __name__ == "__main__":
    unittest.main()
