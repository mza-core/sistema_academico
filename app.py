import os
from io import BytesIO

from flask import Flask, flash, redirect, render_template, request, send_file, url_for
from mysql.connector import Error

from db import (
    IntegrityError,
    database_label,
    execute,
    execute_many,
    fetch_all,
    fetch_one,
    is_sqlite,
)
from relatorios import gerar_relatorio_json, gerar_relatorio_pdf


app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "sistema-academico-dev")


def env_flag(nome, default=False):
    valor = os.getenv(nome)
    if valor is None:
        return default
    return valor.lower() in {"1", "true", "yes", "on"}


def get_required_values(campos):
    dados = {}
    erros = []
    for campo, rotulo in campos.items():
        valor = request.form.get(campo, "").strip()
        dados[campo] = valor
        if not valor:
            erros.append(f"Preencha o campo {rotulo}.")
    return dados, erros


def parse_positive_int(valor, rotulo, erros):
    if not valor:
        return None

    try:
        numero = int(valor)
    except ValueError:
        erros.append(f"O campo {rotulo} deve ser um numero inteiro.")
        return None

    if numero <= 0:
        erros.append(f"O campo {rotulo} deve ser maior que zero.")
        return None

    return numero


def get_optional_id(campo, rotulo, tabela):
    valor = request.form.get(campo, "").strip()
    if not valor:
        return None, None
    return validate_id(valor, rotulo, tabela)


def get_required_id(campo, rotulo, tabela):
    valor = request.form.get(campo, "").strip()
    if not valor:
        return None, f"Selecione {rotulo}."
    return validate_id(valor, rotulo, tabela)


def validate_id(valor, rotulo, tabela):
    if not valor.isdigit():
        return None, f"{rotulo.capitalize()} invalido."

    identificador = int(valor)
    registro = fetch_one(
        f"SELECT id FROM {tabela} WHERE id = %s AND ativo = 1", (identificador,)
    )
    if not registro:
        return None, f"{rotulo.capitalize()} nao encontrado."

    return identificador, None


def flash_validation_errors(erros):
    for erro in erros:
        flash(erro, "error")


def get_dashboard_counts():
    return {
        "alunos": fetch_one("SELECT COUNT(*) AS total FROM alunos WHERE ativo = 1")[
            "total"
        ],
        "professores": fetch_one(
            "SELECT COUNT(*) AS total FROM professores WHERE ativo = 1"
        )["total"],
        "disciplinas": fetch_one(
            "SELECT COUNT(*) AS total FROM disciplinas WHERE ativo = 1"
        )["total"],
        "matriculas": fetch_one(
            "SELECT COUNT(*) AS total FROM matriculas WHERE ativo = 1"
        )["total"],
    }


def get_dados_relatorio_banco():
    alunos = fetch_all(
        """
        SELECT id, nome, cpf, matricula, curso,
               CASE WHEN ativo = 1 THEN 'ativo' ELSE 'removido' END AS status,
               criado_em, removido_em
          FROM alunos
         ORDER BY nome
        """
    )
    professores = fetch_all(
        """
        SELECT id, nome, cpf, registro, area,
               CASE WHEN ativo = 1 THEN 'ativo' ELSE 'removido' END AS status,
               criado_em, removido_em
          FROM professores
         ORDER BY nome
        """
    )
    disciplinas = fetch_all(
        """
        SELECT d.id, d.nome, d.codigo, d.carga_horaria,
               COALESCE(p.nome, 'Sem professor') AS professor,
               CASE WHEN d.ativo = 1 THEN 'ativa' ELSE 'removida' END AS status,
               d.criado_em, d.removido_em
          FROM disciplinas d
          LEFT JOIN professores p ON p.id = d.professor_id
         ORDER BY d.nome
        """
    )
    matriculas = fetch_all(
        """
        SELECT m.id, a.nome AS aluno, a.matricula,
               d.nome AS disciplina, d.codigo,
               CASE WHEN m.ativo = 1 THEN 'ativa' ELSE 'removida' END AS status,
               m.criado_em, m.removido_em
          FROM matriculas m
          JOIN alunos a ON a.id = m.aluno_id
          JOIN disciplinas d ON d.id = m.disciplina_id
         ORDER BY d.nome, a.nome
        """
    )

    return {
        "banco": database_label(),
        "alunos": alunos,
        "professores": professores,
        "disciplinas": disciplinas,
        "matriculas": matriculas,
    }


@app.errorhandler(Error)
def handle_database_error(error):
    return render_template("erro.html", error=error), 500


@app.route("/")
def index():
    counts = get_dashboard_counts()
    disciplinas = fetch_all(
        """
        SELECT d.id, d.nome, d.codigo, d.carga_horaria,
               COALESCE(p.nome, 'Sem professor') AS professor,
               COUNT(m.aluno_id) AS total_alunos
          FROM disciplinas d
          LEFT JOIN professores p ON p.id = d.professor_id AND p.ativo = 1
          LEFT JOIN matriculas m ON m.disciplina_id = d.id AND m.ativo = 1
         WHERE d.ativo = 1
         GROUP BY d.id, d.nome, d.codigo, d.carga_horaria, p.nome
         ORDER BY d.nome
        """
    )
    return render_template(
        "index.html",
        counts=counts,
        database_label=database_label(),
        disciplinas=disciplinas,
    )


@app.get("/relatorios/json")
def baixar_relatorio_json():
    conteudo = gerar_relatorio_json(get_dados_relatorio_banco())
    return send_file(
        BytesIO(conteudo.encode("utf-8")),
        mimetype="application/json",
        as_attachment=True,
        download_name="relatorio_academico.json",
    )


@app.get("/relatorios/pdf")
def baixar_relatorio_pdf():
    conteudo = gerar_relatorio_pdf(get_dados_relatorio_banco())
    return send_file(
        BytesIO(conteudo),
        mimetype="application/pdf",
        as_attachment=True,
        download_name="relatorio_academico.pdf",
    )


@app.route("/alunos", methods=["GET", "POST"])
def alunos():
    if request.method == "POST":
        dados, erros = get_required_values(
            {
                "nome": "Nome",
                "cpf": "CPF",
                "matricula": "Matricula",
                "curso": "Curso",
            }
        )
        if erros:
            flash_validation_errors(erros)
            return redirect(url_for("alunos"))

        try:
            execute(
                """
                INSERT INTO alunos (nome, cpf, matricula, curso)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    dados["nome"],
                    dados["cpf"],
                    dados["matricula"],
                    dados["curso"],
                ),
            )
            flash("Aluno cadastrado com sucesso.", "success")
        except IntegrityError:
            flash("Ja existe aluno com este CPF ou matricula.", "warning")
        return redirect(url_for("alunos"))

    pesquisa = request.args.get("pesquisa", "").strip()
    filtros = ["a.ativo = 1"]
    params = ()
    if pesquisa:
        filtros.append("LOWER(a.nome) LIKE LOWER(%s)")
        params = (f"%{pesquisa}%",)
    filtro_nome = "WHERE " + " AND ".join(filtros)

    group_concat = (
        "GROUP_CONCAT(d.nome, ', ')"
        if is_sqlite()
        else "GROUP_CONCAT(d.nome ORDER BY d.nome SEPARATOR ', ')"
    )
    lista = fetch_all(
        f"""
        SELECT a.*,
               {group_concat} AS disciplinas
          FROM alunos a
          LEFT JOIN matriculas m ON m.aluno_id = a.id AND m.ativo = 1
          LEFT JOIN disciplinas d ON d.id = m.disciplina_id AND d.ativo = 1
         {filtro_nome}
         GROUP BY a.id
         ORDER BY a.nome
        """,
        params,
    )
    return render_template("alunos.html", alunos=lista, pesquisa=pesquisa)


@app.route("/alunos/<int:aluno_id>/editar", methods=["GET", "POST"])
def editar_aluno(aluno_id):
    aluno = fetch_one(
        "SELECT * FROM alunos WHERE id = %s AND ativo = 1", (aluno_id,)
    )
    if not aluno:
        flash("Aluno nao encontrado.", "warning")
        return redirect(url_for("alunos"))

    if request.method == "POST":
        dados, erros = get_required_values(
            {
                "nome": "Nome",
                "cpf": "CPF",
                "matricula": "Matricula",
                "curso": "Curso",
            }
        )
        if erros:
            flash_validation_errors(erros)
            return redirect(url_for("editar_aluno", aluno_id=aluno_id))

        try:
            execute(
                """
                UPDATE alunos
                   SET nome = %s, cpf = %s, matricula = %s, curso = %s
                 WHERE id = %s
                """,
                (
                    dados["nome"],
                    dados["cpf"],
                    dados["matricula"],
                    dados["curso"],
                    aluno_id,
                ),
            )
            flash("Aluno atualizado com sucesso.", "success")
            return redirect(url_for("alunos"))
        except IntegrityError:
            flash("Ja existe aluno com este CPF ou matricula.", "warning")

    return render_template("editar_aluno.html", aluno=aluno)


@app.post("/alunos/<int:aluno_id>/excluir")
def excluir_aluno(aluno_id):
    aluno = fetch_one("SELECT id FROM alunos WHERE id = %s AND ativo = 1", (aluno_id,))
    if not aluno:
        flash("Aluno nao encontrado.", "warning")
        return redirect(url_for("alunos"))

    execute_many(
        [
            (
                """
                UPDATE matriculas
                   SET ativo = 0, removido_em = CURRENT_TIMESTAMP
                 WHERE aluno_id = %s AND ativo = 1
                """,
                (aluno_id,),
            ),
            (
                """
                UPDATE alunos
                   SET ativo = 0, removido_em = CURRENT_TIMESTAMP
                 WHERE id = %s
                """,
                (aluno_id,),
            ),
        ]
    )
    flash("Aluno removido da interface. O historico continua nos relatorios.", "success")
    return redirect(url_for("alunos"))


@app.route("/professores", methods=["GET", "POST"])
def professores():
    if request.method == "POST":
        dados, erros = get_required_values(
            {
                "nome": "Nome",
                "cpf": "CPF",
                "registro": "Registro",
                "area": "Area",
            }
        )
        if erros:
            flash_validation_errors(erros)
            return redirect(url_for("professores"))

        try:
            execute(
                """
                INSERT INTO professores (nome, cpf, registro, area)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    dados["nome"],
                    dados["cpf"],
                    dados["registro"],
                    dados["area"],
                ),
            )
            flash("Professor cadastrado com sucesso.", "success")
        except IntegrityError:
            flash("Ja existe professor com este CPF ou registro.", "warning")
        return redirect(url_for("professores"))

    group_concat = (
        "GROUP_CONCAT(d.nome, ', ')"
        if is_sqlite()
        else "GROUP_CONCAT(d.nome ORDER BY d.nome SEPARATOR ', ')"
    )
    lista = fetch_all(
        f"""
        SELECT p.*,
               {group_concat} AS disciplinas
          FROM professores p
          LEFT JOIN disciplinas d ON d.professor_id = p.id AND d.ativo = 1
         WHERE p.ativo = 1
         GROUP BY p.id
         ORDER BY p.nome
        """
    )
    return render_template("professores.html", professores=lista)


@app.route("/professores/<int:professor_id>/editar", methods=["GET", "POST"])
def editar_professor(professor_id):
    professor = fetch_one(
        "SELECT * FROM professores WHERE id = %s AND ativo = 1", (professor_id,)
    )
    if not professor:
        flash("Professor nao encontrado.", "warning")
        return redirect(url_for("professores"))

    if request.method == "POST":
        dados, erros = get_required_values(
            {
                "nome": "Nome",
                "cpf": "CPF",
                "registro": "Registro",
                "area": "Area",
            }
        )
        if erros:
            flash_validation_errors(erros)
            return redirect(url_for("editar_professor", professor_id=professor_id))

        try:
            execute(
                """
                UPDATE professores
                   SET nome = %s, cpf = %s, registro = %s, area = %s
                 WHERE id = %s
                """,
                (
                    dados["nome"],
                    dados["cpf"],
                    dados["registro"],
                    dados["area"],
                    professor_id,
                ),
            )
            flash("Professor atualizado com sucesso.", "success")
            return redirect(url_for("professores"))
        except IntegrityError:
            flash("Ja existe professor com este CPF ou registro.", "warning")

    return render_template("editar_professor.html", professor=professor)


@app.post("/professores/<int:professor_id>/excluir")
def excluir_professor(professor_id):
    professor = fetch_one(
        "SELECT id FROM professores WHERE id = %s AND ativo = 1", (professor_id,)
    )
    if not professor:
        flash("Professor nao encontrado.", "warning")
        return redirect(url_for("professores"))

    execute_many(
        [
            (
                """
                UPDATE disciplinas
                   SET professor_id = NULL
                 WHERE professor_id = %s
                """,
                (professor_id,),
            ),
            (
                """
                UPDATE professores
                   SET ativo = 0, removido_em = CURRENT_TIMESTAMP
                 WHERE id = %s
                """,
                (professor_id,),
            ),
        ]
    )
    flash(
        "Professor removido da interface. As disciplinas ficaram sem professor.",
        "success",
    )
    return redirect(url_for("professores"))


@app.route("/disciplinas", methods=["GET", "POST"])
def disciplinas():
    if request.method == "POST":
        dados, erros = get_required_values(
            {
                "nome": "Nome",
                "codigo": "Codigo",
                "carga_horaria": "Carga horaria",
            }
        )
        carga_horaria = parse_positive_int(
            dados["carga_horaria"], "Carga horaria", erros
        )
        professor_id, erro_professor = get_optional_id(
            "professor_id", "professor", "professores"
        )
        if erro_professor:
            erros.append(erro_professor)

        if erros:
            flash_validation_errors(erros)
            return redirect(url_for("disciplinas"))

        try:
            execute(
                """
                INSERT INTO disciplinas (nome, codigo, carga_horaria, professor_id)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    dados["nome"],
                    dados["codigo"],
                    carga_horaria,
                    professor_id,
                ),
            )
            flash("Disciplina cadastrada com sucesso.", "success")
        except IntegrityError:
            flash("Ja existe disciplina com este codigo.", "warning")
        return redirect(url_for("disciplinas"))

    professores_lista = fetch_all(
        "SELECT id, nome FROM professores WHERE ativo = 1 ORDER BY nome"
    )
    lista = fetch_all(
        """
        SELECT d.*, COALESCE(p.nome, 'Sem professor') AS professor,
               COUNT(m.aluno_id) AS total_alunos
          FROM disciplinas d
          LEFT JOIN professores p ON p.id = d.professor_id AND p.ativo = 1
          LEFT JOIN matriculas m ON m.disciplina_id = d.id AND m.ativo = 1
         WHERE d.ativo = 1
         GROUP BY d.id, p.nome
         ORDER BY d.nome
        """
    )
    return render_template(
        "disciplinas.html", disciplinas=lista, professores=professores_lista
    )


@app.route("/disciplinas/<int:disciplina_id>/editar", methods=["GET", "POST"])
def editar_disciplina(disciplina_id):
    disciplina = fetch_one(
        "SELECT * FROM disciplinas WHERE id = %s AND ativo = 1", (disciplina_id,)
    )
    if not disciplina:
        flash("Disciplina nao encontrada.", "warning")
        return redirect(url_for("disciplinas"))

    professores_lista = fetch_all(
        "SELECT id, nome FROM professores WHERE ativo = 1 ORDER BY nome"
    )

    if request.method == "POST":
        dados, erros = get_required_values(
            {
                "nome": "Nome",
                "codigo": "Codigo",
                "carga_horaria": "Carga horaria",
            }
        )
        carga_horaria = parse_positive_int(
            dados["carga_horaria"], "Carga horaria", erros
        )
        professor_id, erro_professor = get_optional_id(
            "professor_id", "professor", "professores"
        )
        if erro_professor:
            erros.append(erro_professor)

        if erros:
            flash_validation_errors(erros)
            return redirect(url_for("editar_disciplina", disciplina_id=disciplina_id))

        try:
            execute(
                """
                UPDATE disciplinas
                   SET nome = %s, codigo = %s, carga_horaria = %s, professor_id = %s
                 WHERE id = %s
                """,
                (
                    dados["nome"],
                    dados["codigo"],
                    carga_horaria,
                    professor_id,
                    disciplina_id,
                ),
            )
            flash("Disciplina atualizada com sucesso.", "success")
            return redirect(url_for("disciplinas"))
        except IntegrityError:
            flash("Ja existe disciplina com este codigo.", "warning")

    return render_template(
        "editar_disciplina.html",
        disciplina=disciplina,
        professores=professores_lista,
    )


@app.post("/disciplinas/<int:disciplina_id>/excluir")
def excluir_disciplina(disciplina_id):
    disciplina = fetch_one(
        "SELECT id FROM disciplinas WHERE id = %s AND ativo = 1", (disciplina_id,)
    )
    if not disciplina:
        flash("Disciplina nao encontrada.", "warning")
        return redirect(url_for("disciplinas"))

    execute_many(
        [
            (
                """
                UPDATE matriculas
                   SET ativo = 0, removido_em = CURRENT_TIMESTAMP
                 WHERE disciplina_id = %s AND ativo = 1
                """,
                (disciplina_id,),
            ),
            (
                """
                UPDATE disciplinas
                   SET ativo = 0, removido_em = CURRENT_TIMESTAMP
                 WHERE id = %s
                """,
                (disciplina_id,),
            ),
        ]
    )
    flash(
        "Disciplina removida da interface. O historico continua nos relatorios.",
        "success",
    )
    return redirect(url_for("disciplinas"))


@app.route("/matriculas", methods=["GET", "POST"])
def matriculas():
    if request.method == "POST":
        aluno_id, erro_aluno = get_required_id("aluno_id", "aluno", "alunos")
        disciplina_id, erro_disciplina = get_required_id(
            "disciplina_id", "disciplina", "disciplinas"
        )
        erros = [erro for erro in (erro_aluno, erro_disciplina) if erro]
        if erros:
            flash_validation_errors(erros)
            return redirect(url_for("matriculas"))

        matricula_existente = fetch_one(
            """
            SELECT id, ativo
              FROM matriculas
             WHERE aluno_id = %s AND disciplina_id = %s
            """,
            (aluno_id, disciplina_id),
        )

        if matricula_existente and matricula_existente["ativo"]:
            flash("Este aluno ja esta matriculado nessa disciplina.", "warning")
        elif matricula_existente:
            execute(
                """
                UPDATE matriculas
                   SET ativo = 1, removido_em = NULL
                 WHERE id = %s
                """,
                (matricula_existente["id"],),
            )
            flash("Matricula reativada com sucesso.", "success")
        else:
            try:
                execute(
                    """
                    INSERT INTO matriculas (aluno_id, disciplina_id, ativo)
                    VALUES (%s, %s, 1)
                    """,
                    (aluno_id, disciplina_id),
                )
                flash("Aluno matriculado com sucesso.", "success")
            except IntegrityError:
                flash("Este aluno ja esta matriculado nessa disciplina.", "warning")
        return redirect(url_for("matriculas"))

    alunos_lista = fetch_all(
        "SELECT id, nome, matricula FROM alunos WHERE ativo = 1 ORDER BY nome"
    )
    disciplinas_lista = fetch_all(
        "SELECT id, nome, codigo FROM disciplinas WHERE ativo = 1 ORDER BY nome"
    )
    lista = fetch_all(
        """
        SELECT m.id, a.nome AS aluno, a.matricula, d.nome AS disciplina, d.codigo
          FROM matriculas m
          JOIN alunos a ON a.id = m.aluno_id AND a.ativo = 1
          JOIN disciplinas d ON d.id = m.disciplina_id AND d.ativo = 1
         WHERE m.ativo = 1
         ORDER BY d.nome, a.nome
        """
    )
    return render_template(
        "matriculas.html",
        alunos=alunos_lista,
        disciplinas=disciplinas_lista,
        matriculas=lista,
    )


@app.route("/matriculas/<int:matricula_id>/editar", methods=["GET", "POST"])
def editar_matricula(matricula_id):
    matricula = fetch_one(
        """
        SELECT m.*
          FROM matriculas m
          JOIN alunos a ON a.id = m.aluno_id AND a.ativo = 1
          JOIN disciplinas d ON d.id = m.disciplina_id AND d.ativo = 1
         WHERE m.id = %s AND m.ativo = 1
        """,
        (matricula_id,),
    )
    if not matricula:
        flash("Matricula nao encontrada.", "warning")
        return redirect(url_for("matriculas"))

    alunos_lista = fetch_all(
        "SELECT id, nome, matricula FROM alunos WHERE ativo = 1 ORDER BY nome"
    )
    disciplinas_lista = fetch_all(
        "SELECT id, nome, codigo FROM disciplinas WHERE ativo = 1 ORDER BY nome"
    )

    if request.method == "POST":
        aluno_id, erro_aluno = get_required_id("aluno_id", "aluno", "alunos")
        disciplina_id, erro_disciplina = get_required_id(
            "disciplina_id", "disciplina", "disciplinas"
        )
        erros = [erro for erro in (erro_aluno, erro_disciplina) if erro]
        if erros:
            flash_validation_errors(erros)
            return redirect(url_for("editar_matricula", matricula_id=matricula_id))

        try:
            execute(
                """
                UPDATE matriculas
                   SET aluno_id = %s, disciplina_id = %s, ativo = 1, removido_em = NULL
                 WHERE id = %s
                """,
                (
                    aluno_id,
                    disciplina_id,
                    matricula_id,
                ),
            )
            flash("Matricula atualizada com sucesso.", "success")
            return redirect(url_for("matriculas"))
        except IntegrityError:
            flash("Este aluno ja esta matriculado nessa disciplina.", "warning")

    return render_template(
        "editar_matricula.html",
        matricula=matricula,
        alunos=alunos_lista,
        disciplinas=disciplinas_lista,
    )


@app.post("/matriculas/<int:matricula_id>/excluir")
def excluir_matricula(matricula_id):
    matricula = fetch_one(
        "SELECT id FROM matriculas WHERE id = %s AND ativo = 1", (matricula_id,)
    )
    if not matricula:
        flash("Matricula nao encontrada.", "warning")
        return redirect(url_for("matriculas"))

    execute(
        """
        UPDATE matriculas
           SET ativo = 0, removido_em = CURRENT_TIMESTAMP
         WHERE id = %s
        """,
        (matricula_id,),
    )
    flash("Matricula removida da interface. O registro continua no banco.", "success")
    return redirect(url_for("matriculas"))


if __name__ == "__main__":
    app.run(debug=env_flag("FLASK_DEBUG"))
