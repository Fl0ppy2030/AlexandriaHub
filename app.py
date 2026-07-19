import os
from dotenv import load_dotenv
import webbrowser

from flask import Flask, render_template, request, redirect, flash, abort, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
import requests
from datetime import datetime, timedelta

def registrar_log(tipo, livro, aluno):
    log = Log(
        tipo=tipo,
        livro_titulo=livro.titulo,
        aluno_nome=aluno.nome
    )
    db.session.add(log)
    db.session.commit()

env = os.environ.get('FLASK_ENV', 'production')
if env == 'test':
    load_dotenv('.env.test')
else:
    load_dotenv()

app = Flask(__name__)

app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY')

app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL')

app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

if env != 'test':
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        "connect_args": {
            "sslmode": "require"
        }
    }
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# ---------------- MODELOS ----------------

class Usuario(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True)
    password = db.Column(db.String(200))
    is_admin = db.Column(db.Boolean, default=False)

class Livro(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(120))
    autor = db.Column(db.String(120))
    genero = db.Column(db.String(100))
    editora = db.Column(db.String(100))
    ano = db.Column(db.Integer)
    quantidade = db.Column(db.Integer, default=1)
    capa_url = db.Column(db.String(300))
    descricao = db.Column(db.Text)

class Aluno(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100))
    matricula = db.Column(db.String(20), unique=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuario.id'))
    

class Emprestimo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    livro_id = db.Column(db.Integer, db.ForeignKey('livro.id'))
    aluno_id = db.Column(db.Integer, db.ForeignKey('aluno.id'))

    data_emprestimo = db.Column(db.DateTime, default=datetime.utcnow)
    data_devolucao = db.Column(db.DateTime)

    livro = db.relationship('Livro')
    aluno = db.relationship('Aluno')

class Log(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    tipo = db.Column(db.String(20))
    livro_titulo = db.Column(db.String(120))
    aluno_nome = db.Column(db.String(100))
    data = db.Column(db.DateTime, default=datetime.utcnow)

@login_manager.user_loader
def load_user(user_id):
    return Usuario.query.get(int(user_id))

# ---------------- APIs ----------------

def buscar_capa(titulo):
    try:
        r = requests.get("https://openlibrary.org/search.json", params={"q": titulo}, timeout=5)
        for item in r.json().get("docs", []):
            if item.get("cover_i"):
                return f"https://covers.openlibrary.org/b/id/{item['cover_i']}-L.jpg"
    except:
        pass
    return ""

def buscar_descricao(titulo):
    try:
        r = requests.get(f"https://www.googleapis.com/books/v1/volumes?q={titulo}", timeout=5)
        for item in r.json().get("items", []):
            desc = item.get("volumeInfo", {}).get("description")
            if desc:
                return desc[:400] + "..."
    except:
        pass
    return "Sem descrição."

# ---------------- AUTOCOMPLETE ----------------

@app.route('/buscar_livros')
def buscar_livros():
    q = request.args.get('q', '').strip()

    if not q:
        return jsonify({"livros": []})

    resultados = []

    # -------- GOOGLE --------
    try:
        response = requests.get(
            "https://www.googleapis.com/books/v1/volumes",
            params={"q": q, "maxResults": 5},
            timeout=5
        )

        if response.status_code == 200:
            data = response.json()

            for item in data.get("items", []):
                volume = item.get("volumeInfo", {})

                resultados.append({
                    "titulo": volume.get("title", "Sem título"),
                    "autor": ", ".join(volume.get("authors", [])) if volume.get("authors") else "Autor desconhecido",
                    "capa": volume.get("imageLinks", {}).get("thumbnail", ""),
                    "descricao": (volume.get("description") or "Sem descrição.")[:400] + "..."
                })

        else:
            print("Google bloqueou:", response.status_code)

    except Exception as e:
        print("Erro Google:", e)

    # -------- FALLBACK --------
    if not resultados:
        try:
            r = requests.get("https://openlibrary.org/search.json", params={"q": q}, timeout=5)
            data = r.json()

            for item in data.get("docs", [])[:5]:
                resultados.append({
                    "titulo": item.get("title", "Sem título"),
                    "autor": ", ".join(item.get("author_name", [])) if item.get("author_name") else "Autor desconhecido",
                    "capa": f"https://covers.openlibrary.org/b/id/{item.get('cover_i')}-M.jpg" if item.get("cover_i") else "",
                    "descricao": "Descrição não disponível."
                })

        except Exception as e:
            print("Erro OpenLibrary:", e)

    return jsonify({"livros": resultados})

# ---------------- ROTAS ----------------

@app.route('/')
def home():
    return redirect('/login')

# LOGIN
@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        user = Usuario.query.filter_by(username=request.form['username']).first()

        if user and check_password_hash(user.password, request.form['password']):
            login_user(user)
            return redirect('/admin' if user.is_admin else '/meu_acervo')

        flash("Login inválido")

    return render_template('login.html')

# CADASTRO
@app.route('/cadastro', methods=['GET','POST'])
def cadastro():
    if request.method == 'POST':
        nome = request.form.get('nome')
        ra = request.form.get('username')  # RA
        password = request.form.get('password')

        if not nome or not ra or not password:
            flash("Preencha todos os campos")
            return redirect('/cadastro')

        if Usuario.query.filter_by(username=ra).first():
            flash("Usuário já existe")
            return redirect('/cadastro')

        if Aluno.query.filter_by(matricula=ra).first():
            flash("RA já cadastrado")
            return redirect('/cadastro')

        user = Usuario(
            username=ra,
            password=generate_password_hash(password),
            is_admin=False
        )

        aluno = Aluno(
            nome=nome,
            matricula=ra
        )

        db.session.add(user)
        db.session.add(aluno)
        db.session.commit()

        login_user(user)
        return redirect('/meu_acervo')

    return render_template('cadastro.html')

# LOGOUT
@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect('/login')


@app.route('/aluno/<int:id>')
@login_required
def ver_aluno(id):
    aluno = Aluno.query.get_or_404(id)
    emprestimos = Emprestimo.query.filter_by(aluno_id=id).all()

    return render_template('aluno_detalhe.html', aluno=aluno, emprestimos=emprestimos, now=datetime.now())

@app.route('/buscar', methods=['GET'])
def buscar():
    q = request.args.get('q', '').strip()

    if not q:
        return jsonify([])

    livros = Livro.query.filter(
        (Livro.titulo.ilike(f"%{q}%")) |
        (Livro.autor.ilike(f"%{q}%"))
    ).all()

    resultado = []

    for l in livros:
        resultado.append({
            "id": l.id,
            "titulo": l.titulo,
            "autor": l.autor,
            "capa": l.capa_url
        })

    return jsonify(resultado)

# ---------------- ADMIN ----------------

@app.route('/admin')
@login_required
def admin():
    if not current_user.is_admin:
        abort(403)

    from datetime import datetime
    from sqlalchemy import func

    # Dados para o dashboard
    total_livros = Livro.query.count()
    total_alunos = Aluno.query.count()
    total_emprestimos = Emprestimo.query.count()
    atrasados = sum(
        1 for e in Emprestimo.query.all()
        if e.data_devolucao and e.data_devolucao < datetime.now()
    )

    # Empréstimos por mês (últimos 6 meses)
    from collections import defaultdict
    emprestimos_por_mes = defaultdict(int)
    for e in Emprestimo.query.all():
        chave = e.data_emprestimo.strftime('%m/%Y')
        emprestimos_por_mes[chave] += 1

    # Top 5 livros mais emprestados
    from sqlalchemy import func
    top_livros_query = db.session.query(
        Livro.titulo,
        func.count(Emprestimo.id).label('total')
    ).join(Emprestimo).group_by(Livro.titulo).order_by(func.count(Emprestimo.id).desc()).limit(5).all()

    top_livros = [[row.titulo, row.total] for row in top_livros_query]

    return render_template(
        'admin.html',
        livros=Livro.query.all(),
        alunos=Aluno.query.all(),
        alugados=Emprestimo.query.all(),
        now=datetime.now(),
        total_livros=total_livros,
        total_alunos=total_alunos,
        total_emprestimos=total_emprestimos,
        atrasados=atrasados,
        emprestimos_por_mes=dict(emprestimos_por_mes),
        top_livros=top_livros
    )

# ADD LIVRO
@app.route('/add_livro', methods=['POST'])
@login_required
def add_livro():
    if not current_user.is_admin:
        abort(403)

    titulo = request.form.get('titulo')

    if not titulo:
        flash("Título obrigatório")
        return redirect('/admin')
    
    ano = request.form.get('ano')

     # trata ano vazio
    if ano and ano.strip():
        ano = int(ano)
    else:
        ano = None

    livro = Livro(
        titulo=titulo,
        autor=request.form.get('autor'),
        genero=request.form.get('genero'),
        editora=request.form.get('editora'),
        ano=ano,
        quantidade=int(request.form.get('quantidade') or 1),
        capa_url=request.form.get('capa_url') or buscar_capa(titulo),
        descricao=request.form.get('descricao') or buscar_descricao(titulo)
    )

    db.session.add(livro)
    db.session.commit()

    return redirect('/admin')

# EDITAR LIVRO
@app.route('/editar_livro/<int:id>', methods=['POST'])
@login_required
def editar_livro(id):
    if not current_user.is_admin:
        abort(403)

    livro = Livro.query.get_or_404(id)

    livro.titulo = request.form.get('titulo')
    livro.autor = request.form.get('autor')
    livro.quantidade = int(request.form.get('quantidade') or 1)
    livro.capa_url = request.form.get('capa_url')
    livro.descricao = request.form.get('descricao')
    livro.genero = request.form.get('genero')
    livro.editora = request.form.get('editora')
    livro.ano = int(request.form.get('ano')) if request.form.get('ano') else None

    db.session.commit()

    return redirect('/admin')

# DELETE LIVRO
@app.route('/delete_livro/<int:id>')
@login_required
def delete_livro(id):
    if not current_user.is_admin:
        abort(403)

    livro = Livro.query.get_or_404(id)

    Emprestimo.query.filter_by(livro_id=id).delete()

    db.session.delete(livro)
    db.session.commit()

    return redirect('/admin')

# ADD ALUNO
@app.route('/add_aluno', methods=['POST'])
@login_required
def add_aluno():
    if not current_user.is_admin:
        abort(403)

    nome = request.form.get('nome')
    matricula = request.form.get('matricula')
    senha = request.form.get('senha')

    if not nome or not matricula or not senha:
        flash("Preencha tudo")
        return redirect('/admin')

    if Aluno.query.filter_by(matricula=matricula).first():
        flash("Matrícula já existe")
        return redirect('/admin')

    if Usuario.query.filter_by(username=matricula).first():
        flash("Usuário já existe")
        return redirect('/admin')

    aluno = Aluno(nome=nome, matricula=matricula)

    user = Usuario(
        username=matricula,
        password=generate_password_hash(senha),
        is_admin=False
    )

    db.session.add(aluno)
    db.session.add(user)
    db.session.commit()

    return redirect('/admin')

# EDITAR ALUNO
@app.route('/editar_aluno/<int:id>', methods=['POST'])
@login_required
def editar_aluno(id):
    if not current_user.is_admin:
        abort(403)

    aluno = Aluno.query.get_or_404(id)
    usuario = Usuario.query.filter_by(username=aluno.matricula).first()

    nome = request.form.get('nome')
    matricula = request.form.get('matricula')
    senha = request.form.get('senha')

    if not nome or not matricula:
        flash("Preencha os campos obrigatórios")
        return redirect('/admin')

    # verifica duplicação de matrícula
    outro = Aluno.query.filter(Aluno.matricula == matricula, Aluno.id != id).first()
    if outro:
        flash("Matrícula já em uso")
        return redirect('/admin')

    # Atualiza aluno
    aluno.nome = nome
    aluno.matricula = matricula

    # Atualiza usuário vinculado
    if usuario:
        usuario.username = matricula
        if senha:
            usuario.password = generate_password_hash(senha)

    db.session.commit()
    return redirect('/admin')

# DELETE ALUNO
@app.route('/delete_aluno/<int:id>')
@login_required
def delete_aluno(id):
    if not current_user.is_admin:
        abort(403)

    aluno = Aluno.query.get_or_404(id)

    Emprestimo.query.filter_by(aluno_id=id).delete()

    db.session.delete(aluno)
    db.session.commit()

    return redirect('/admin')

# EMPRESTAR
@app.route('/alugar', methods=['POST'])
@login_required
def alugar():
    if not current_user.is_admin:
        abort(403)

    livro = Livro.query.get_or_404(request.form['livro_id'])
    aluno = Aluno.query.get_or_404(request.form['aluno_id'])

    if livro.quantidade <= 0:
        flash("Sem estoque")
        return redirect('/admin')

    livro.quantidade -= 1

    dias = max(1, int(request.form.get('dias') or 7))
    data_devolucao = datetime.now() + timedelta(days=dias)

    emp = Emprestimo(
        livro_id=livro.id,
        aluno_id=aluno.id,
        data_devolucao=data_devolucao
    )

    db.session.add(emp)
    db.session.commit()

    # LOG DO EMPRÉSTIMO
    registrar_log("EMPRÉSTIMO", livro, aluno)

    return redirect('/admin')

# DEVOLVER
@app.route('/devolver/<int:id>')
@login_required
def devolver(id):
    if not current_user.is_admin:
        abort(403)

    emp = Emprestimo.query.get_or_404(id)

    livro = emp.livro
    aluno = emp.aluno

    livro.quantidade += 1

    # LOG DA DEVOLUÇÃO
    registrar_log("DEVOLUÇÃO", livro, aluno)

    db.session.delete(emp)
    db.session.commit()

    return redirect('/admin')

# RELATÓRIOS
@app.route('/relatorios')
@login_required
def relatorios():

    if not current_user.is_admin:
        abort(403)

    return render_template("relatorios.html")

# RELATÓRIO
@app.route('/gerar_relatorio')
@login_required
def gerar_relatorio():

    if not current_user.is_admin:
        abort(403)

    ano = int(request.args.get("ano"))
    mes = int(request.args.get("mes"))

    emprestimos = Emprestimo.query.all()

    if mes == 0:

        emprestimos = [
            e for e in emprestimos
            if e.data_emprestimo.year == ano
        ]

    else:

        emprestimos = [
            e for e in emprestimos
            if e.data_emprestimo.year == ano
            and e.data_emprestimo.month == mes
        ]

    return render_template(
        "relatorio_resultado.html",
        emprestimos=emprestimos,
        ano=ano,
        mes=mes
    )

# ---------------- USUARIO ----------------

@app.route('/meu_acervo')
@login_required
def usuario():
    aluno = Aluno.query.filter_by(matricula=current_user.username).first()

    return render_template(
        'usuario.html',
        livros=Livro.query.all(),
        aluno=aluno
    )

# ----------------- LOGS -----------------

@app.route('/logs')
@login_required
def ver_logs():
    if not current_user.is_admin:
        abort(403)

    logs = Log.query.order_by(Log.data.desc()).all()

    return render_template("logs.html", logs=logs)

# ---------------- START ----------------

with app.app_context():
    db.create_all()

    admin_username = os.environ.get('ADMIN_USERNAME', 'admin')
    admin_password = os.environ.get('ADMIN_PASSWORD', 'admin123')

    if not Usuario.query.filter_by(username=admin_username).first():
        db.session.add(Usuario(
            username=admin_username,
            password=generate_password_hash(admin_password),
            is_admin=True
        ))
        db.session.commit()

if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port)
