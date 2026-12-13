"""Etapa 12 — triagem (D-44): classificação, medidas de imagem, leitura do JPEG e carga dos modelos.

Sem CR2: imagens sintéticas e os modelos que vêm com o programa. Os testes com fotos reais ficam em
``tests/integration/test_triagem_corpus.py``.
"""
from __future__ import annotations

import hashlib
import os
import pickle
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from conftest import RAIZ

from aeroraw.core.errors import ErroAeroRAW, ModeloIndisponivel, TriagemIndisponivel
from aeroraw.triagem import analise, medidas as md, modelos as mod
from aeroraw.triagem.resultado import (
    LIMITES, METODO, Classificacao, MedidasTriagem, Nitidez, Olhos, RostoMedido, Sensibilidade, classificar,
    nota_nitidez,
)

PASTA_MODELOS = RAIZ / "src" / "aeroraw" / "resources" / "modelos"


def rosto(olhos=100.0, piscar=0.05, crete=0.45, crete_olhos=0.45) -> RostoMedido:
    return RostoMedido((0.4, 0.3, 0.2, 0.3), olhos, 0.99, piscar, crete, crete_olhos)


def medidas(*rostos: RostoMedido, laplaciano: float = 200.0) -> MedidasTriagem:
    return MedidasTriagem(METODO, 2592, 1728, tuple(rostos), laplaciano)


def textura(lado: int = 400, semente: int = 3) -> np.ndarray:
    """Cena sintética com detalhe fino e bordas (ruído suavizado + quadrados), em cinza uint8."""
    rng = np.random.default_rng(semente)
    img = cv2.GaussianBlur(rng.random((lado, lado), np.float32), (0, 0), 1.0)
    img = (img - img.min()) / (img.max() - img.min())
    for i in range(0, lado, 50):
        img[i:i + 25, i // 2:i // 2 + 25] = 1.0
    return (img * 255).astype(np.uint8)


# ------------------------------------------------------------------ classificação
def test_sem_rosto_usa_o_laplaciano_e_olhos_na():
    baixo, alto = LIMITES[Sensibilidade.MEDIA].laplaciano
    for valor, esperado in ((baixo - 1, Nitidez.BORRADA), ((baixo + alto) / 2, Nitidez.INCERTA), (alto, Nitidez.NITIDA)):
        c = classificar(medidas(laplaciano=valor))
        assert (c.nitidez, c.olhos, c.fonte) == (esperado, Olhos.NA, "imagem")


@pytest.mark.parametrize("sensibilidade", [Sensibilidade.MEDIA, Sensibilidade.ALTA])
def test_borrada_sem_rosto_medida_na_calibracao_nao_passa_como_nitida(sensibilidade):
    for valor in (87.2, 97.3):  # Etapa 17: duas fotos borradas que o limite antigo aprovava
        assert classificar(medidas(laplaciano=valor), sensibilidade).nitidez is not Nitidez.NITIDA
    assert classificar(medidas(laplaciano=130.2), sensibilidade).nitidez is Nitidez.NITIDA  # menor nítida do acervo


def test_rosto_nitido_so_com_as_duas_medidas_altas():
    lim = LIMITES[Sensibilidade.MEDIA]
    alto_c, alto_o = lim.crete[1], lim.crete_olhos[1]
    assert classificar(medidas(rosto(crete=alto_c, crete_olhos=alto_o))).nitidez is Nitidez.NITIDA
    # uma das duas na faixa incerta: incerta
    assert classificar(medidas(rosto(crete=alto_c, crete_olhos=alto_o - 0.01))).nitidez is Nitidez.INCERTA
    # qualquer uma abaixo do limite de baixo: borrada (o caso do rosto grande tremido, Etapa 12)
    assert classificar(medidas(rosto(crete=0.45, crete_olhos=lim.crete_olhos[0] - 0.01))).nitidez is Nitidez.BORRADA
    assert classificar(medidas(rosto(crete=lim.crete[0] - 0.01, crete_olhos=0.5))).nitidez is Nitidez.BORRADA


def test_rosto_manda_mesmo_com_fundo_desfocado():
    """Retrato com fundo desfocado de propósito: a foto inteira tem laplaciano baixo, o rosto está nítido."""
    c = classificar(medidas(rosto(crete=0.5, crete_olhos=0.5), laplaciano=3.0))
    assert (c.nitidez, c.fonte) == (Nitidez.NITIDA, "rosto")


def test_olhos_basta_um_rosto_relevante_fechado():
    aberto, fechado = rosto(olhos=100, piscar=0.05), rosto(olhos=90, piscar=0.6)
    assert classificar(medidas(aberto, fechado)).olhos is Olhos.FECHADOS
    incerto = rosto(olhos=90, piscar=sum(LIMITES[Sensibilidade.MEDIA].piscar) / 2)
    assert classificar(medidas(aberto, incerto)).olhos is Olhos.INCERTO
    assert classificar(medidas(aberto, incerto, fechado)).olhos is Olhos.FECHADOS
    assert classificar(medidas(aberto)).olhos is Olhos.ABERTOS


def test_rosto_pequeno_do_fundo_nao_conta():
    """Plateia: um rosto com menos de 60% do tamanho do maior não decide olhos nem nitidez."""
    principal = rosto(olhos=200, piscar=0.05, crete=0.5, crete_olhos=0.5)
    fundo = rosto(olhos=110, piscar=0.9, crete=0.1, crete_olhos=0.1)
    m = medidas(principal, fundo)
    assert m.relevantes() == (principal,)
    c = classificar(m)
    assert (c.nitidez, c.olhos) == (Nitidez.NITIDA, Olhos.ABERTOS)


def test_sensibilidade_alta_nunca_marca_menos_que_a_baixa():
    """Para qualquer medida: se a Baixa marca, a Média e a Alta também; se a Alta aprova, as outras também."""
    ordem = (Sensibilidade.BAIXA, Sensibilidade.MEDIA, Sensibilidade.ALTA)
    gravidade_n = {Nitidez.NITIDA: 0, Nitidez.INCERTA: 1, Nitidez.BORRADA: 2}
    gravidade_o = {Olhos.ABERTOS: 0, Olhos.INCERTO: 1, Olhos.FECHADOS: 2}
    for valor in np.linspace(0.15, 0.55, 81):
        for m in (medidas(rosto(crete=valor, crete_olhos=valor + 0.01, piscar=valor)),
                  medidas(laplaciano=float(valor) * 250)):
            cs = [classificar(m, s) for s in ordem]
            assert [gravidade_n[c.nitidez] for c in cs] == sorted(gravidade_n[c.nitidez] for c in cs)
            if m.rostos:
                assert [gravidade_o[c.olhos] for c in cs] == sorted(gravidade_o[c.olhos] for c in cs)


def test_limites_coerentes():
    for lim in LIMITES.values():
        for par in (lim.crete, lim.crete_olhos, lim.laplaciano, lim.piscar):
            assert par[0] <= par[1]


def test_nota_vai_de_0_a_100_e_cresce_com_a_nitidez():
    notas = [nota_nitidez(medidas(rosto(crete=v, crete_olhos=v + 0.01))) for v in np.linspace(0.1, 0.7, 61)]
    assert notas == sorted(notas) and notas[0] == 0 and notas[-1] == 100
    notas = [nota_nitidez(medidas(laplaciano=v)) for v in (0.0, 1.0, 10.0, 62.0, 300.0, 5000.0)]
    assert notas == sorted(notas) and notas[0] == 0 and notas[3] == 50 and notas[-1] == 100


def test_resultados_atravessam_processos():
    m = medidas(rosto(), rosto(olhos=70))
    c = classificar(m)
    assert pickle.loads(pickle.dumps(m)) == m and pickle.loads(pickle.dumps(c)) == c
    assert isinstance(c, Classificacao)


def test_modulo_de_resultado_nao_carrega_opencv_nem_numpy():
    """A interface importa o resultado: ele não pode carregar o OpenCV (memória e tempo de abertura)."""
    codigo = ("import sys, aeroraw.triagem.resultado; "
              "print(sorted(m for m in ('cv2', 'numpy', 'rawpy') if m in sys.modules))")
    saida = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, check=True,
                           env={**os.environ, "PYTHONPATH": str(RAIZ / "src")})
    assert saida.stdout.strip() == "[]"


# ------------------------------------------------------------------ medidas
def test_crete_cai_com_o_desfoque_e_nao_depende_do_contraste():
    img = textura()
    valores = [md.crete(cv2.GaussianBlur(img, (0, 0), s) if s else img) for s in (0, 1, 2, 4)]
    assert valores == sorted(valores, reverse=True) and valores[0] - valores[-1] > 0.3
    metade = (img // 2 + 64).astype(np.uint8)  # mesmo conteúdo com metade do contraste
    assert abs(md.crete(metade) - valores[0]) < 0.03


def test_crete_pega_tremido_numa_direcao_so():
    img = textura()
    tremido = cv2.filter2D(img, -1, np.full((1, 15), 1 / 15, np.float32))  # movimento horizontal
    assert md.crete(tremido) < md.crete(img) - 0.2


def test_crete_de_imagem_lisa_e_zero():
    assert md.crete(np.full((60, 60), 128, np.uint8)) == 0.0


def test_laplaciano_cai_com_o_desfoque():
    img = textura(800)
    valores = [md.laplaciano_p90(cv2.GaussianBlur(img, (0, 0), s) if s else img) for s in (0, 2, 4)]
    assert valores == sorted(valores, reverse=True) and valores[0] > 4 * valores[-1]


def test_recorte_alinhado_deixa_os_olhos_na_horizontal_e_volta_para_a_imagem():
    rgb = np.zeros((600, 800, 3), np.uint8)
    caixa = np.array([300, 200, 120, 150], np.float32)
    olhos = np.array([[330, 260], [390, 240]], np.float32)  # rosto inclinado
    recorte, inversa = md.recorte_alinhado(rgb, caixa, olhos, 1.4)
    assert recorte.shape == (256, 256, 3)
    ida = cv2.invertAffineTransform(inversa)
    nos_recorte = olhos @ ida[:, :2].T + ida[:, 2]
    assert abs(nos_recorte[0, 1] - nos_recorte[1, 1]) < 1e-3          # olhos na mesma altura
    centro = np.array([128.0, 128.0]) @ inversa[:, :2].T + inversa[:, 2]
    assert np.allclose(centro, (360, 275), atol=1e-3)                 # centro do recorte = centro da caixa
    lado = np.linalg.norm(inversa[:, 0]) * 256
    assert lado == pytest.approx(1.4 * 150, rel=1e-4)                 # margem sobre o maior lado da caixa


def test_faixa_dos_olhos_vai_para_a_escala_fixa():
    cinza = textura(800)
    pontos = np.zeros((478, 2), np.float32)
    pontos[:] = (400, 400)
    pontos[list(md.PONTOS_FAIXA_OLHOS)] = [(300 + 20 * i, 380 + (i % 3) * 10) for i in range(len(md.PONTOS_FAIXA_OLHOS))]
    faixa = md.faixa_dos_olhos(cinza, pontos, olhos_px=160)
    assert 0 < faixa.shape[1] < 100   # 260 px de largura (+10% de cada lado) reduzidos a 1/4


# ------------------------------------------------------------------ JPEG da prévia
def _jpeg(largura: int, altura: int) -> bytes:
    ok, dados = cv2.imencode(".jpg", np.full((altura, largura, 3), 90, np.uint8))
    assert ok
    return dados.tobytes()


def test_dimensoes_jpeg_pelo_cabecalho():
    assert analise.dimensoes_jpeg(_jpeg(300, 200)) == (300, 200)
    assert analise.dimensoes_jpeg(b"") is None
    assert analise.dimensoes_jpeg(b"\x89PNG\r\n\x1a\n" + bytes(40)) is None
    assert analise.dimensoes_jpeg(b"\xff\xd8\xff\xda\x00\x08" + bytes(20)) is None  # dados sem SOF antes


def test_dimensoes_jpeg_nunca_levanta_com_dados_danificados():
    """A prévia vem de dentro de um arquivo de fora: 3000 versões corrompidas não podem levantar nem travar."""
    original = bytearray(_jpeg(320, 240))
    rng = np.random.default_rng(7)
    for _ in range(3000):
        d = bytearray(original)
        for pos in rng.integers(0, 64, rng.integers(1, 6)):
            d[pos] = int(rng.integers(0, 256))
        corte = int(rng.integers(2, len(d)))
        resultado = analise.dimensoes_jpeg(bytes(d[:corte]))
        assert resultado is None or (isinstance(resultado, tuple) and len(resultado) == 2)


@pytest.mark.parametrize("dimensoes, fator", [
    ((5184, 3456), 2), ((6000, 4000), 2), ((8688, 5792), 2), ((5760, 3840), 2), ((3456, 2304), 1),
    ((2592, 1728), 1), ((1600, 1200), 1), ((20736, 13824), 8), (None, 1),
])
def test_fator_de_reducao_nunca_desce_abaixo_da_escala_da_analise(dimensoes, fator):
    assert analise.fator_reducao(dimensoes) == fator


def test_decodificar_jpeg_limita_o_lado_maior():
    rgb = analise.decodificar_jpeg(_jpeg(6000, 4000), girar_pelo_exif=False)
    assert rgb.shape == (1728, 2592, 3) and rgb.dtype == np.uint8 and rgb.flags.c_contiguous
    pequeno = analise.decodificar_jpeg(_jpeg(1000, 700), girar_pelo_exif=False)
    assert pequeno.shape == (700, 1000, 3)   # nunca amplia
    assert analise.decodificar_jpeg(b"nada disso", girar_pelo_exif=False) is None


# ------------------------------------------------------------------ modelos
def test_modelos_do_programa_conferem_com_o_sha256_registrado():
    for arquivo, esperado in mod.ARQUIVOS.values():
        assert hashlib.sha256((PASTA_MODELOS / arquivo).read_bytes()).hexdigest() == esperado
    assert (PASTA_MODELOS / "LICENSE-YuNet.txt").is_file() and (PASTA_MODELOS / "LICENSE-Apache-2.0.txt").is_file()


@pytest.fixture
def sem_modelos_carregados():
    mod.descarregar()
    yield
    mod.descarregar()


def test_modelo_diferente_do_esperado_e_recusado(monkeypatch, sem_modelos_carregados):
    nome, _ = mod.ARQUIVOS["malha"]
    monkeypatch.setitem(mod.ARQUIVOS, "malha", (nome, "0" * 64))
    with pytest.raises(ModeloIndisponivel) as erro:
        mod.carregar()
    assert "SHA-256" in erro.value.detalhe and nome in erro.value.detalhe


def test_modelo_ausente_e_recusado(monkeypatch, sem_modelos_carregados):
    monkeypatch.setitem(mod.ARQUIVOS, "expressoes", ("nao_existe.tflite", "0" * 64))
    with pytest.raises(ModeloIndisponivel):
        mod.carregar()


def test_modelos_carregam_de_pasta_com_acentos(tmp_path, monkeypatch, sem_modelos_carregados):
    """O OpenCV do Windows não abre caminhos com acentos; os modelos vão por bytes e precisam funcionar."""
    pasta = tmp_path / "Usuário João" / "Programação"
    shutil.copytree(PASTA_MODELOS, pasta)
    monkeypatch.setattr(mod.resources, "files", lambda _pacote: Path(pasta))
    m = mod.carregar()
    assert m.detector is not None and m.malha is not None and m.expressoes is not None


def test_carrega_uma_vez_por_processo(sem_modelos_carregados):
    assert mod.carregar() is mod.carregar()


def test_imagem_sem_rosto(sem_modelos_carregados):
    rgb = np.ascontiguousarray(np.dstack([textura(900)] * 3)[:600])
    m = analise.analisar_imagem(rgb, mod.carregar())
    assert m.metodo == METODO and (m.largura, m.altura) == (900, 600)
    assert m.rostos == () and m.laplaciano > 0
    assert classificar(m).olhos is Olhos.NA


def test_erros_novos_atravessam_processos():
    for classe in (ModeloIndisponivel, TriagemIndisponivel):
        e = ErroAeroRAW.de_dict(classe(detalhe="x").para_dict())
        assert type(e) is classe and e.detalhe == "x" and e.mensagem == classe.mensagem_padrao
