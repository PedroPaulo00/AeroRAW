"""Etapa 9 — auditoria com CR2 reais.

- fuzzing: amostra reproduzível da campanha de ``tools/fuzz_cr2.py`` (a campanha completa fica no
  QUALITY_REPORT);
- cor: o MESMO CR2 convertido em ProPhoto, Adobe e sRGB descreve as mesmas cores, lidas com um
  leitor de ICC independente (``tests/auditoria_cor.py``) a partir do perfil incorporado em cada PNG;
- GPS: preservado por padrão e removido com "remover dados pessoais" (coordenadas fictícias, gravadas
  só numa cópia);
- rede e outros programas: ganchos de auditoria do Python (PEP 578) no processo de trabalho e no
  principal durante uma conversão pela interface;
- duas instâncias do programa gravando o mesmo nome na mesma pasta;
- caminhos difíceis e datas de captura danificadas, com CR2 reais.
"""
import importlib.util
import json
import os
import shutil
import sys
import threading
from dataclasses import replace
from pathlib import Path

import ajudantes_worker as aj
import cv2
import numpy as np
import pytest
from auditoria_cor import D50, PerfilMatriz, delta_e_2000, icc_do_png, lab_de_xyz
from conftest import RAIZ, arquivo_do_corpus, esperar

from aeroraw.config import settings
from aeroraw.config.modes import OpcoesGravacao, OpcoesRevelacao
from aeroraw.config.paths import caminho_exiftool
from aeroraw.core.color import EspacoCor
from aeroraw.core.errors import ArquivoInacessivel, FalhaGravacao, caminhos_longos_ativos
from aeroraw.core.hashing import sha256_arquivo, sha256_pixels
from aeroraw.core.metadata import executar_exiftool
from aeroraw.core.validator import decodificar_libpng
from aeroraw.jobs import fila
from aeroraw.jobs.previa import itens_da_lista
from aeroraw.jobs.tasks import converter_arquivo
from aeroraw.jobs.worker import ProcessoTrabalho

pytestmark = pytest.mark.corpus

PEQUENO = "EOS_350D__IMG_1707.CR2"
SATURADO = "EOS_7D_ISO1250.CR2"  # muitas cores fora do sRGB (D-08)
RAPIDA = OpcoesGravacao(compressao=1)
REFS = json.loads((RAIZ / "tests" / "regressao" / "referencias.json").read_text(encoding="utf-8"))["arquivos"]


@pytest.fixture(scope="module")
def trabalho():
    with ProcessoTrabalho() as t:
        yield t


def _converter(trabalho, cr2, pasta, orv=None, og=RAPIDA, limite=600):
    og = replace(og, pasta_destino=str(pasta))
    return trabalho.executar(converter_arquivo, str(cr2), orv, og, tempo_limite=limite)


def _ler(caminho, *argumentos) -> dict:
    return json.loads(executar_exiftool(["-j", "-G1", "-a", *argumentos, os.path.abspath(caminho)]).decode("utf-8"))[0]


# ------------------------------------------------------------------ fuzzing
def _ferramenta_fuzz():
    if "fuzz_cr2" not in sys.modules:
        spec = importlib.util.spec_from_file_location("fuzz_cr2", RAIZ / "tools" / "fuzz_cr2.py")
        modulo = importlib.util.module_from_spec(spec)
        sys.modules["fuzz_cr2"] = modulo  # as dataclasses do módulo exigem o registro
        spec.loader.exec_module(modulo)
    return sys.modules["fuzz_cr2"]


def test_fuzzing_amostra_reproduzivel(tmp_path):
    """24 cópias danificadas (10 casos especiais + 14 sorteados com semente fixa): nenhuma violação,
    nenhuma queda, travamento, falha inesperada ou PNG recusado, nenhum ExifTool órfão."""
    resumo = _ferramenta_fuzz().executar([arquivo_do_corpus(PEQUENO)], quantidade=14, semente=2026,
                                         saida=tmp_path)
    assert resumo["casos"] == 24
    assert resumo["violacoes"] == [] and resumo["para_analisar"] == [] and resumo["exiftool_orfaos"] == []
    # contraprova de que a amostra exercita os dois lados: há recusas tipadas e há conversões
    assert resumo["conversao"].get("convertido", 0) >= 1 and resumo["conversao"].get("arquivo_corrompido", 0) >= 1
    # a triagem (Etapa 12) também passou por cada caso: analisou umas e recusou outras com erro tipado
    assert sum(resumo["triagem"].values()) == 24 and resumo["triagem"].get("analisado", 0) >= 1
    assert len(resumo["triagem"]) >= 2


# ------------------------------------------------------------------ cor
_ESPACOS = (EspacoCor.PROPHOTO, EspacoCor.ADOBE_RGB, EspacoCor.SRGB)


@pytest.mark.parametrize("nome", [PEQUENO, SATURADO])
def test_mesma_cor_nos_tres_espacos(tmp_path, trabalho, nome):
    """Medido na Etapa 9 (1 de cada 9 pixels): ΔE2000 média 0,004–0,008, p99 ≤ 0,030, máx ≤ 0,074.
    Uma diferença perceptível começa perto de 1; um perfil trocado dá dezenas (contraprova abaixo)."""
    labs, rgbs, perfis, cortado = {}, {}, {}, None
    for espaco in _ESPACOS:
        r = _converter(trabalho, arquivo_do_corpus(nome), tmp_path / espaco.name, OpcoesRevelacao(espaco=espaco))
        perfil = PerfilMatriz(icc_do_png(r.caminho_png))
        assert perfil.versao == 4 and np.allclose(perfil.iluminante, D50, atol=1e-4)
        assert np.allclose(perfil.para_xyz(np.ones((1, 3)))[0], D50, atol=2e-3)  # branco do perfil = D50
        bgr = cv2.imdecode(np.fromfile(r.caminho_png, np.uint8), cv2.IMREAD_UNCHANGED)  # libpng
        Path(r.caminho_png).unlink()
        rgb = bgr[::3, ::3, ::-1]
        del bgr
        corte = (rgb == 0).any(axis=2) | (rgb == 65535).any(axis=2)
        cortado = corte if cortado is None else (cortado | corte)
        rgbs[espaco], perfis[espaco] = rgb.astype(np.float64) / 65535.0, perfil
        labs[espaco] = lab_de_xyz(perfil.para_xyz(rgbs[espaco]))
    dentro = ~cortado
    assert dentro.mean() > 0.8  # medido: 97,5% (350D) e 84,3% (7D ISO 1250)
    for a, b in ((EspacoCor.PROPHOTO, EspacoCor.ADOBE_RGB), (EspacoCor.PROPHOTO, EspacoCor.SRGB),
                 (EspacoCor.ADOBE_RGB, EspacoCor.SRGB)):
        de = delta_e_2000(labs[a][dentro], labs[b][dentro])
        assert de.mean() < 0.02 and np.percentile(de, 99) < 0.1 and de.max() < 0.25, (a.name, b.name, de.max())
    # contraprova: os pixels sRGB lidos com o perfil Adobe (perfil errado) são detectados
    errado = lab_de_xyz(perfis[EspacoCor.ADOBE_RGB].para_xyz(rgbs[EspacoCor.SRGB]))
    assert np.percentile(delta_e_2000(labs[EspacoCor.PROPHOTO][dentro], errado[dentro]), 99) > 2


# ------------------------------------------------------------------ ISO alto
USUARIO = sorted((RAIZ / "tests" / "corpus_usuario").glob("*.CR2"))  # 4 das 5 em ISO 3200 (locais)


@pytest.mark.parametrize("cr2", ["corpus/EOS_7D_ISO1250.CR2", "corpus/EOS_350D__IMG_1707.CR2",
                                 *[f"corpus_usuario/{p.name}" for p in USUARIO]], ids=lambda c: Path(c).stem)
def test_preto_da_libraw_igual_a_area_mascarada(cr2):
    """Nível de preto em ISO alto: com mais ruído, um preto errado corta sombras ou desloca a cor.
    Medido na Etapa 9 (ISO 100 a 3200): diferença ≤ 1,01 DN = arredondamento do preto inteiro."""
    from aeroraw.core.metadata import ler_metadados
    from aeroraw.core.raw_decoder import abrir_raw

    caminho = RAIZ / "tests" / cr2
    if not caminho.exists():
        pytest.skip(f"{cr2} ausente")
    _esq, topo, _dir, baixo = ler_metadados(caminho).bordas_sensor
    with abrir_raw(caminho) as raw:
        if raw.raw_pattern is None:
            pytest.skip("sRAW: sem mosaico de cores")
        margem_esq, margem_topo = raw.sizes.left_margin, raw.sizes.top_margin
        # pixels sem luz: colunas antes da margem da LibRaw (entre a margem e a borda oficial da
        # câmera já há pixels com luz), longe das transições
        area = raw.raw_image[topo:baixo + 1, 4:margem_esq - 4].astype(np.float64)
        padrao, preto = raw.raw_pattern.copy(), list(raw.black_level_per_channel)
    linhas = np.arange(topo, baixo + 1)[:, None]
    colunas = np.arange(4, margem_esq - 4)[None, :]
    cfa = padrao[(linhas - margem_topo) % 2, (colunas - margem_esq) % 2]
    for canal in range(4):
        medida = area[cfa == canal]
        assert medida.size > 10_000
        assert abs(medida.mean() - preto[canal]) <= 1.5, (canal, preto[canal], medida.mean())


# ------------------------------------------------------------------ GPS
_GPS_FICTICIO = ["-GPSLatitude=10.5", "-GPSLatitudeRef=S", "-GPSLongitude=20.25", "-GPSLongitudeRef=W",
                 "-GPSAltitude=3", "-GPSAltitudeRef=0"]  # ponto no meio do oceano Atlântico


def test_gps_preservado_por_padrao_e_removido_com_a_opcao(tmp_path, trabalho):
    cr2 = tmp_path / "com_gps.CR2"
    shutil.copyfile(arquivo_do_corpus(PEQUENO), cr2)
    executar_exiftool(["-q", "-overwrite_original", *_GPS_FICTICIO, str(cr2)])  # só na CÓPIA
    gps_cr2 = {k: v for k, v in _ler(cr2, "-n", "-GPS:all").items() if k.startswith("GPS:")}
    assert gps_cr2["GPS:GPSLatitude"] == 10.5 and gps_cr2["GPS:GPSLongitudeRef"] == "W"

    (item, erro), = trabalho.executar(itens_da_lista, [str(cr2)])
    assert erro is None and item.inspecao.metadados.tem_gps

    padrao = _converter(trabalho, cr2, tmp_path / "padrao")
    gps_png = {k: v for k, v in _ler(padrao.caminho_png, "-n", "-GPS:all").items() if k.startswith("GPS:")}
    assert gps_png == gps_cr2  # copiado inteiro, sem alteração

    sem = _converter(trabalho, cr2, tmp_path / "sem", og=OpcoesGravacao(compressao=1, remover_dados_pessoais=True))
    assert not [k for k in _ler(sem.caminho_png, "-GPS:all") if k.startswith("GPS:")]
    assert ("Dados pessoais removidos", True) in [(i.nome, i.aprovado) for i in sem.itens]
    # pixels iguais com e sem GPS: só os metadados mudam
    assert sha256_pixels(decodificar_libpng(padrao.caminho_png)) == sha256_pixels(decodificar_libpng(sem.caminho_png))


# ------------------------------------------------------------------ rede, programas e registro
def _normal(caminho) -> str:
    return os.path.normcase(os.path.abspath(str(caminho)))


def _eventos_proibidos(eventos, programas_permitidos, processo_de_trabalho=False):
    """Todo evento vigiado é proibido, exceto iniciar um programa permitido.

    Cada ``subprocess.Popen`` permitido autoriza o ``_winapi.CreateProcess`` que o realiza (os
    argumentos deste chegam corrompidos no Python 3.12; ver ``ajudantes_worker``). Com
    ``processo_de_trabalho``, um CreateProcess sem Popen também vale: é o ``multiprocessing``
    iniciando o processo de trabalho, que nunca usa o ``subprocess``.
    """
    permitidos = {_normal(p) for p in programas_permitidos}
    proibidos, pendentes = [], 0
    for evento, programa, args in eventos:
        if evento == "subprocess.Popen" and programa is not None and _normal(programa) in permitidos:
            pendentes += 1
        elif evento == "_winapi.CreateProcess" and pendentes:
            pendentes -= 1
        elif not (evento == "_winapi.CreateProcess" and processo_de_trabalho):
            proibidos.append((evento, programa, args))
    return proibidos


def test_conversao_no_processo_de_trabalho_sem_rede_e_so_com_o_exiftool(tmp_path):
    with ProcessoTrabalho() as t:  # processo próprio: o gancho de auditoria não sai mais dele
        eventos, png = t.executar(aj.converter_sob_auditoria, str(arquivo_do_corpus(PEQUENO)), str(tmp_path),
                                  tempo_limite=600)
    assert Path(png).is_file()
    exiftool = [e for e, programa, _ in eventos if e == "subprocess.Popen" and _normal(programa) == _normal(caminho_exiftool())]
    assert len(exiftool) >= 3  # contraprova: o gancho enxergou cada partida do ExifTool
    assert _eventos_proibidos(eventos, [caminho_exiftool()]) == []


_VIGIANDO = threading.Event()
_EVENTOS_PRINCIPAL: list = []
_GANCHO_INSTALADO = []


def _gancho_principal(evento, args):
    if _VIGIANDO.is_set() and evento.startswith(aj.EVENTOS_VIGIADOS):
        _EVENTOS_PRINCIPAL.append(aj.registro_evento(evento, args))


def test_interface_sem_rede_e_so_com_o_processo_de_trabalho(app, tmp_path):
    """Processo principal (interface) durante lista, conversão, triagem e a janela da IA desligada: só cria processos de
    trabalho (o próprio Python) e nunca toca rede nem o registro do Windows."""
    from aeroraw.ui.janela import JanelaPrincipal

    if not _GANCHO_INSTALADO:  # um gancho não sai mais: instalado uma vez e ligado só aqui
        sys.addaudithook(_gancho_principal)
        _GANCHO_INSTALADO.append(True)
    _EVENTOS_PRINCIPAL.clear()
    _VIGIANDO.set()
    try:
        j = JanelaPrincipal(settings.Configuracoes())
        j.perguntar = lambda *_: pytest.fail("pergunta inesperada")
        j.opcoes.definir_pasta(str(tmp_path))
        j.adicionar([str(arquivo_do_corpus(PEQUENO))])
        esperar(lambda: not j.leve.ocupado)
        j.converter()
        esperar(lambda: not j.ocupado, limite=600)
        # Etapa 16: triagem (D-44) e a janela da IA desligada (D-47), que só lê o que está guardado
        j.analisar()
        esperar(lambda: not j.ocupado, limite=300)
        assert j._com_triagem, "a análise precisa ter rodado"
        j.lista.selectAll()
        j.avaliar_com_ia()
        dialogo = j.dialogo
        assert dialogo is not None and not dialogo.ligada.isChecked()
        esperar(lambda: dialogo._em_curso is None, limite=120)
        dialogo.reject()
        j.encerrar()
    finally:
        _VIGIANDO.clear()
    assert list(tmp_path.glob("*.png"))
    assert any(e == "_winapi.CreateProcess" for e, _, _ in _EVENTOS_PRINCIPAL)  # contraprova: viu o trabalho nascer
    # a interface não inicia programa algum pelo subprocess (nem o ExifTool: ele roda no trabalho)
    assert _eventos_proibidos(_EVENTOS_PRINCIPAL, [], processo_de_trabalho=True) == []


# ------------------------------------------------------------------ duas instâncias
def test_duas_instancias_gravando_o_mesmo_nome_na_mesma_pasta(tmp_path):
    """Duas filas independentes (como duas janelas do programa abertas) convertem, AO MESMO TEMPO,
    dois IMG_0001.CR2 de pastas diferentes para a mesma pasta de destino."""
    saida = tmp_path / "saida"
    cr2s = []
    for cartao in ("cartao_a", "cartao_b"):
        (tmp_path / cartao).mkdir()
        cr2s.append(tmp_path / cartao / "IMG_0001.CR2")
        shutil.copyfile(arquivo_do_corpus(PEQUENO), cr2s[-1])
    og = OpcoesGravacao(pasta_destino=str(saida), compressao=1)
    eventos: list = []
    trava = threading.Lock()

    def anotar(evento):
        with trava:
            eventos.append(evento)

    lotes = [fila.Lote([fila.Pedido(str(c), str(c))], OpcoesRevelacao(), og, anotar) for c in cr2s]
    for lote in lotes:
        lote.iniciar()
    for lote in lotes:
        assert lote.esperar(600)
    fins = [e for e in eventos if e.tipo == "terminou"]
    assert len(fins) == 2 and all(e.erro is None and e.saida.relatorio["resultado"] == "aprovado" for e in fins)
    assert sorted(p.name for p in saida.iterdir()) == ["IMG_0001 (1).png", "IMG_0001.png"]  # nada sobrescrito
    for png in saida.iterdir():
        assert sha256_pixels(decodificar_libpng(png)) == REFS[PEQUENO]["sha256_pixels"]


# ------------------------------------------------------------------ caminhos difíceis
@pytest.mark.parametrize("relativo", [
    "Fotos ação 📷 日本 Ελλάδα/-foto 📷 ç.CR2",   # emoji, outros alfabetos, nome começando com "-"
    "simbolos/foto [1] #2 %20 ;&'.CR2",
    "reservado/CON.CR2",                         # nome reservado do DOS (o Windows 11 aceita com extensão)
], ids=["unicode", "simbolos", "reservado"])
def test_caminhos_dificeis_convertem(tmp_path, trabalho, relativo):
    cr2 = tmp_path / relativo
    cr2.parent.mkdir(parents=True)
    shutil.copyfile(arquivo_do_corpus(PEQUENO), cr2)
    antes = sha256_arquivo(cr2)
    (item, erro), = trabalho.executar(itens_da_lista, [str(cr2)])
    assert erro is None and item.inspecao.metadados.modelo == "Canon EOS 350D DIGITAL"
    r = _converter(trabalho, cr2, cr2.parent)
    assert Path(r.caminho_png).name == cr2.stem + ".png"
    assert all(i.aprovado is not False for i in r.itens) and sha256_arquivo(cr2) == antes
    assert sha256_pixels(decodificar_libpng(r.caminho_png)) == REFS[PEQUENO]["sha256_pixels"]


@pytest.mark.skipif(caminhos_longos_ativos(), reason="o Windows desta máquina aceita caminhos longos")
def test_foto_em_caminho_longo_demais_tem_mensagem_clara(tmp_path, trabalho):
    raiz = Path("\\\\?\\" + str(tmp_path)) / ("pasta_comprida_" + "x" * 100)
    pasta = raiz / ("outra_pasta_" + "y" * 100)
    pasta.mkdir(parents=True)  # o prefixo \\?\ é só para o teste conseguir criar a foto
    try:
        shutil.copyfile(arquivo_do_corpus(PEQUENO), pasta / "foto.CR2")
        cr2 = str(pasta / "foto.CR2")[4:]  # o caminho como o usuário o veria
        assert len(cr2) > 259
        (item, erro), = trabalho.executar(itens_da_lista, [cr2])
        assert item is None and erro["codigo"] == "arquivo_inacessivel" and "Mova a foto" in erro["mensagem"]
        with pytest.raises(ArquivoInacessivel, match="limite do Windows"):
            _converter(trabalho, cr2, tmp_path)
        assert list(tmp_path.glob("*.png")) == []
    finally:
        shutil.rmtree(raiz)  # a limpeza do pytest não alcança caminhos longos


@pytest.mark.skipif(caminhos_longos_ativos(), reason="o Windows desta máquina aceita caminhos longos")
def test_destino_longo_demais_e_recusado_antes_da_revelacao(tmp_path, monkeypatch):
    """Antes da Etapa 9, o PNG cabia no limite, o parcial não, e a falha só vinha depois da revelação."""
    from aeroraw.jobs import tasks

    monkeypatch.setattr(tasks, "revelar", lambda *a, **k: pytest.fail("revelou antes de recusar o destino"))
    pasta = tmp_path / ("d" * (259 - len(str(tmp_path)) - len("\\EOS_350D__IMG_1707.png") - 1))
    assert len(str(pasta / "EOS_350D__IMG_1707.png")) <= 259  # o PNG caberia; o parcial, não
    with pytest.raises(FalhaGravacao, match="pasta de destino de caminho mais curto"):
        converter_arquivo(str(arquivo_do_corpus(PEQUENO)), None, OpcoesGravacao(pasta_destino=str(pasta)))
    assert list(pasta.iterdir()) == []


# ------------------------------------------------------------------ histórico adulterado
_ESTRANHOS = [None, 0, -1, 2**70, 1e308, float("nan"), "", "x" * 5000, [], {}, True, "<b>negrito</b>",
              [1, "a"], {"a": 1}, "2026-99-99T99:99:99", "../../outro"]


def _caminhos_json(no, prefixo=()):
    yield prefixo
    if isinstance(no, dict):
        for chave, valor in no.items():
            yield from _caminhos_json(valor, prefixo + (chave,))
    elif isinstance(no, list):
        for indice, valor in enumerate(no):
            yield from _caminhos_json(valor, prefixo + (indice,))


def test_relatorio_adulterado_nunca_derruba_o_historico(app, trabalho, tmp_path, monkeypatch):
    """O histórico aponta para relatórios JSON numa pasta do usuário. Qualquer conteúdo — relatório
    real com 300 mutações sorteadas (semente fixa), JSON inválido ou arquivo enorme — tem de virar
    um aviso ou um relatório mostrado, nunca uma exceção na interface."""
    import copy
    import random
    import time

    from aeroraw.core.relatorio import montar_relatorio
    from aeroraw.jobs import historico
    from aeroraw.ui.dialogos import DialogoHistorico, DialogoRelatorio

    r = _converter(trabalho, arquivo_do_corpus(PEQUENO), tmp_path / "png")
    base = montar_relatorio(r)
    arquivo = tmp_path / "relatorio.json"
    assert historico.registrar(base, str(arquivo))
    d = DialogoHistorico(lambda *_: False, lambda *_: True, None)
    d.tabela.selectRow(0)
    caminhos = list(_caminhos_json(base))
    rng = random.Random(9)
    abertos = avisos = 0
    for _ in range(300):
        mutado = copy.deepcopy(base)
        caminho = rng.choice(caminhos)
        if not caminho:
            mutado = rng.choice(_ESTRANHOS)
        else:
            pai = mutado
            for passo in caminho[:-1]:
                pai = pai[passo]
            if rng.random() < 0.25 and isinstance(pai, dict):
                del pai[caminho[-1]]
            else:
                pai[caminho[-1]] = rng.choice(_ESTRANHOS)
        arquivo.write_text(json.dumps(mutado), encoding="utf-8")
        d.aviso.setText("")
        d.ver_relatorio()  # nenhuma exceção pode escapar daqui
        if isinstance(d.relatorio_aberto, DialogoRelatorio):
            abertos += 1
            d.relatorio_aberto.accept()
            esperar(lambda: d.relatorio_aberto is None)
        else:
            avisos += 1
            assert "não pôde ser lido" in d.aviso.text()
    assert abertos > 0 and avisos > 0  # as mutações exercitam os dois caminhos
    assert len(d.findChildren(DialogoRelatorio)) == 0  # nenhum diálogo pela metade ficou preso

    arquivo.write_bytes(b"{" + b" " * (5 * 2**20))  # 5 MB: nunca é lido na linha da interface
    lidos, ler = [], Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: lidos.append(self) or ler(self, *a, **k))
    inicio = time.monotonic()
    d.ver_relatorio()
    assert lidos == [] and time.monotonic() - inicio < 0.5 and "não pôde ser lido" in d.aviso.text()
    arquivo.unlink()
    d.ver_relatorio()
    assert "não está mais disponível" in d.aviso.text()
    d.accept()


# ------------------------------------------------------------------ datas danificadas
@pytest.mark.parametrize("data,no_png", [
    (b"0000:00:00 00:00:00", None),                     # câmera com o relógio nunca ajustado
    (b"2008:05:23 14:51?02", "2008:05:23 14:51:02"),    # o caso achado pelo fuzzing (semente 9, n.º 18)
], ids=["zeros", "separador"])
def test_data_de_captura_danificada_nao_impede_a_conversao(tmp_path, trabalho, data, no_png):
    original = arquivo_do_corpus(PEQUENO).read_bytes()
    assert original.count(b"2008:05:23 14:51:02") == 3  # DateTime, DateTimeOriginal, CreateDate
    cr2 = tmp_path / "data.CR2"
    cr2.write_bytes(original.replace(b"2008:05:23 14:51:02", data))
    r = _converter(trabalho, cr2, tmp_path)
    item = next(i for i in r.itens if i.nome == "Metadados lidos de volta")
    assert item.aprovado and "inválida ou desconhecida" in item.evidencia
    assert r.metadados_png.get("ExifIFD:DateTimeOriginal") == no_png
    # os pixels não dependem da data
    assert sha256_pixels(decodificar_libpng(r.caminho_png)) == REFS[PEQUENO]["sha256_pixels"]
