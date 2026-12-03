"""Controle de adubação orgânica: fabricação, previsão de pronto e aplicação (Flet + SQLite)."""
import os
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import flet as ft

ARQUIVO_BANCO = Path(os.getenv("FLET_APP_STORAGE_DATA") or Path(__file__).parent) / "adubo.db"

# Dias de maturação sugeridos (valores aproximados; você pode alterar em cada lote).
TIPOS = {
    "Composto orgânico": 90,
    "Bokashi": 15,
    "Biofertilizante líquido": 30,
    "Húmus de minhoca": 60,
    "Esterco curtido": 90,
    "Outro": 30,
}
UNIDADES = ["kg", "L"]
FILTROS = ["Todos", "Em maturação", "Prontos", "Aplicados"]


# ---------------------------------------------------------------- Banco de dados
class Banco:
    def __init__(self, caminho=ARQUIVO_BANCO):
        self.con = sqlite3.connect(caminho)
        self.con.row_factory = sqlite3.Row
        self.con.execute("""
            CREATE TABLE IF NOT EXISTS adubos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT NOT NULL,
                quantidade REAL NOT NULL CHECK (quantidade > 0),
                unidade TEXT NOT NULL,
                data_fabricacao TEXT NOT NULL,
                dias INTEGER NOT NULL CHECK (dias >= 0),
                data_aplicacao TEXT,
                local TEXT NOT NULL DEFAULT '',
                obs TEXT NOT NULL DEFAULT ''
            )""")

    def adicionar(self, tipo, quantidade, unidade, fabricacao, dias, obs=""):
        with self.con:
            cur = self.con.execute(
                "INSERT INTO adubos (tipo, quantidade, unidade, data_fabricacao, dias, obs) "
                "VALUES (?, ?, ?, ?, ?, ?)", (tipo, quantidade, unidade, fabricacao, dias, obs))
        return cur.lastrowid

    def atualizar(self, id_, tipo, quantidade, unidade, fabricacao, dias, obs):
        with self.con:
            self.con.execute(
                "UPDATE adubos SET tipo=?, quantidade=?, unidade=?, data_fabricacao=?, dias=?, obs=? "
                "WHERE id=?", (tipo, quantidade, unidade, fabricacao, dias, obs, id_))

    def registrar_aplicacao(self, id_, data_iso, local):
        with self.con:
            self.con.execute("UPDATE adubos SET data_aplicacao=?, local=? WHERE id=?",
                             (data_iso, local, id_))

    def desfazer_aplicacao(self, id_):
        with self.con:
            self.con.execute("UPDATE adubos SET data_aplicacao=NULL, local='' WHERE id=?", (id_,))

    def excluir(self, id_):
        with self.con:
            self.con.execute("DELETE FROM adubos WHERE id=?", (id_,))

    def listar(self, filtro="Todos", hoje=None):
        hoje = hoje or date.today()
        itens = [dict(r) for r in self.con.execute("SELECT * FROM adubos")]
        for a in itens:
            a["pronto"] = previsao(a["data_fabricacao"], a["dias"])
            a["status"] = status(a, hoje)
        if filtro != "Todos":
            alvo = {"Em maturação": "maturando", "Prontos": "pronto", "Aplicados": "aplicado"}[filtro]
            itens = [a for a in itens if a["status"] == alvo]
        # Não aplicados primeiro, por data de pronto; aplicados por último, mais recentes antes.
        itens.sort(key=lambda a: (a["status"] == "aplicado",
                                  a["pronto"] if a["status"] != "aplicado" else "",
                                  "" if a["status"] != "aplicado" else
                                  "".join(chr(255 - ord(c)) for c in a["data_aplicacao"])))
        return itens


def previsao(fabricacao_iso, dias):
    return (date.fromisoformat(fabricacao_iso) + timedelta(days=dias)).isoformat()


def status(adubo, hoje):
    if adubo["data_aplicacao"]:
        return "aplicado"
    return "pronto" if date.fromisoformat(adubo["pronto"]) <= hoje else "maturando"


def texto_status(adubo, hoje=None):
    hoje = hoje or date.today()
    if adubo["status"] == "aplicado":
        return f"Aplicado em {iso_para_br(adubo['data_aplicacao'])}"
    falta = (date.fromisoformat(adubo["pronto"]) - hoje).days
    if falta > 0:
        return f"Pronto em {iso_para_br(adubo['pronto'])} (faltam {falta} dia(s))"
    if falta == 0:
        return "Fica pronto hoje"
    return f"Pronto desde {iso_para_br(adubo['pronto'])} ({-falta} dia(s))"


def br_para_iso(texto):
    return datetime.strptime(texto.strip(), "%d/%m/%Y").date().isoformat()


def iso_para_br(texto):
    return date.fromisoformat(texto).strftime("%d/%m/%Y")


def numero(texto, nome):
    try:
        v = float((texto or "").strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"{nome} inválida.")
    if not 0 < v < float("inf"):
        raise ValueError(f"{nome} deve ser maior que zero.")
    return v


def data(texto, nome):
    try:
        return br_para_iso(texto or "")
    except ValueError:
        raise ValueError(f"{nome}: use dd/mm/aaaa.")


# ---------------------------------------------------------------- Interface
COR = {"maturando": ft.Colors.ORANGE, "pronto": ft.Colors.GREEN, "aplicado": ft.Colors.BLUE_GREY}
ICONE = {"maturando": ft.Icons.HOURGLASS_BOTTOM, "pronto": ft.Icons.CHECK_CIRCLE,
         "aplicado": ft.Icons.GRASS}


def main(page: ft.Page):
    page.title = "Adubação Orgânica"
    page.theme = ft.Theme(color_scheme_seed=ft.Colors.BROWN)
    banco = Banco()
    resumo = ft.Text()
    lista = ft.ListView(expand=True)
    filtro = ft.Dropdown(label="Mostrar", value="Todos", options=[
        ft.DropdownOption(key=f, text=f) for f in FILTROS])

    def fechar(e=None):
        page.pop_dialog()

    def avisar(titulo, texto):
        page.show_dialog(ft.AlertDialog(
            title=ft.Text(titulo), content=ft.Text(texto),
            actions=[ft.TextButton("OK", on_click=fechar)]))

    def atualizar(e=None):
        itens = banco.listar(filtro.value or "Todos")
        lista.controls = [
            ft.ListTile(
                leading=ft.Icon(ICONE[a["status"]], color=COR[a["status"]]),
                title=ft.Text(f"{a['tipo']} · {a['quantidade']:g} {a['unidade']}"),
                subtitle=ft.Text(f"Fabricado em {iso_para_br(a['data_fabricacao'])}\n"
                                 f"{texto_status(a)}"),
                is_three_line=True,
                on_click=lambda e, adubo=a: abrir(adubo))
            for a in itens]
        todos = banco.listar()
        resumo.value = (f"{sum(a['status'] == 'maturando' for a in todos)} em maturação · "
                        f"{sum(a['status'] == 'pronto' for a in todos)} pronto(s) para aplicar · "
                        f"{sum(a['status'] == 'aplicado' for a in todos)} aplicado(s)")
        page.update()

    def formulario(adubo=None):
        novo = adubo is None
        tipo = ft.Dropdown(label="Tipo de adubo", value="Composto orgânico" if novo else adubo["tipo"],
                           options=[ft.DropdownOption(key=t, text=t) for t in TIPOS])
        qtd = ft.TextField(label="Quantidade", keyboard_type=ft.KeyboardType.NUMBER,
                           value="" if novo else f"{adubo['quantidade']:g}".replace(".", ","))
        unidade = ft.Dropdown(label="Unidade", value="kg" if novo else adubo["unidade"],
                              options=[ft.DropdownOption(key=u, text=u) for u in UNIDADES])
        fab = ft.TextField(label="Data de fabricação (dd/mm/aaaa)",
                           value=date.today().strftime("%d/%m/%Y") if novo
                           else iso_para_br(adubo["data_fabricacao"]))
        dias = ft.TextField(label="Dias até ficar pronto", keyboard_type=ft.KeyboardType.NUMBER,
                            value=str(TIPOS["Composto orgânico"] if novo else adubo["dias"]))
        obs = ft.TextField(label="Observações (ingredientes, receita...)", multiline=True,
                           value="" if novo else adubo["obs"])
        previsto = ft.Text()
        erro = ft.Text(color=ft.Colors.RED)

        def calcular(e=None):
            try:
                previsto.value = "Previsão: " + iso_para_br(
                    previsao(data(fab.value, "Data"), int((dias.value or "").strip())))
            except ValueError:
                previsto.value = ""
            page.update()

        def escolheu_tipo(e):
            dias.value = str(TIPOS[tipo.value])
            calcular()

        tipo.on_select = escolheu_tipo
        fab.on_change = calcular
        dias.on_change = calcular

        def salvar(e):
            try:
                q = numero(qtd.value, "Quantidade")
                d = data(fab.value, "Fabricação")
                n = (dias.value or "").strip()
                if not n.isdecimal():
                    raise ValueError("Dias deve ser um número inteiro.")
                if novo:
                    banco.adicionar(tipo.value, q, unidade.value, d, int(n), (obs.value or "").strip())
                else:
                    banco.atualizar(adubo["id"], tipo.value, q, unidade.value, d, int(n),
                                    (obs.value or "").strip())
            except ValueError as ex:
                erro.value = str(ex)
                page.update()
                return
            fechar()
            atualizar()

        calcular()
        page.show_dialog(ft.AlertDialog(
            title=ft.Text("Novo lote de adubo" if novo else "Editar lote"),
            content=ft.Column([tipo, qtd, unidade, fab, dias, previsto, obs, erro],
                              tight=True, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancelar", on_click=fechar),
                     ft.Button("Salvar", on_click=salvar)]))

    def aplicar(adubo):
        dia = ft.TextField(label="Data da aplicação (dd/mm/aaaa)",
                           value=date.today().strftime("%d/%m/%Y"))
        local = ft.TextField(label="Onde foi aplicado (canteiro, horta...)")
        erro = ft.Text(color=ft.Colors.RED)

        def salvar(e):
            try:
                d = data(dia.value, "Aplicação")
            except ValueError as ex:
                erro.value = str(ex)
                page.update()
                return
            banco.registrar_aplicacao(adubo["id"], d, (local.value or "").strip())
            fechar()
            atualizar()

        aviso = ft.Text("Atenção: este adubo ainda está em maturação.",
                        color=ft.Colors.ORANGE, visible=adubo["status"] == "maturando")
        page.show_dialog(ft.AlertDialog(
            title=ft.Text("Registrar aplicação"),
            content=ft.Column([aviso, dia, local, erro], tight=True),
            actions=[ft.TextButton("Cancelar", on_click=fechar),
                     ft.Button("Salvar", on_click=salvar)]))

    def abrir(a):
        def ir(func):
            def f(e):
                fechar()
                func()
            return f

        def excluir():
            def confirmar(e):
                banco.excluir(a["id"])
                fechar()
                atualizar()
            page.show_dialog(ft.AlertDialog(
                modal=True, title=ft.Text("Excluir lote?"),
                actions=[ft.TextButton("Cancelar", on_click=fechar),
                         ft.TextButton("Excluir", on_click=confirmar)]))

        def desfazer():
            banco.desfazer_aplicacao(a["id"])
            atualizar()

        linhas = [f"Fabricação: {iso_para_br(a['data_fabricacao'])}",
                  f"Previsão de pronto: {iso_para_br(a['pronto'])} ({a['dias']} dias)",
                  texto_status(a)]
        if a["local"]:
            linhas.append(f"Local: {a['local']}")
        if a["obs"]:
            linhas.append(f"Obs.: {a['obs']}")
        acoes = [ft.TextButton("Desfazer aplicação", on_click=ir(desfazer))
                 if a["status"] == "aplicado"
                 else ft.Button("Registrar aplicação", on_click=ir(lambda: aplicar(a))),
                 ft.Row([ft.TextButton("Editar", on_click=ir(lambda: formulario(a))),
                         ft.TextButton("Excluir", on_click=ir(excluir))])]
        page.show_dialog(ft.AlertDialog(
            title=ft.Text(f"{a['tipo']} · {a['quantidade']:g} {a['unidade']}"),
            content=ft.Column([ft.Text("\n".join(linhas))] + acoes, tight=True,
                              scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Fechar", on_click=fechar)]))

    filtro.on_select = atualizar
    page.appbar = ft.AppBar(title=ft.Text("Adubação Orgânica"))
    page.floating_action_button = ft.FloatingActionButton(
        icon=ft.Icons.ADD, on_click=lambda e: formulario())
    page.add(ft.SafeArea(expand=True, content=ft.Column([filtro, resumo, lista], expand=True)))
    atualizar()


if __name__ == "__main__":
    ft.run(main)
