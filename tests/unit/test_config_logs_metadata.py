import logging
import time
from pathlib import Path

import pytest

from aeroraw.config import paths, settings
from aeroraw.core import metadata
from aeroraw.core.errors import FalhaMetadados
from aeroraw.logging_setup import configurar_logs


def test_pasta_de_dados_pode_ser_redirecionada(monkeypatch, tmp_path):
    monkeypatch.setenv("AERORAW_DADOS", str(tmp_path))
    assert paths.pasta_dados() == tmp_path


def test_configuracoes_ida_e_volta(tmp_path):
    p = tmp_path / "sub" / "config.json"
    settings.salvar(settings.Configuracoes(tempo_limite_inspecao_s=33), p)
    assert settings.carregar(p).tempo_limite_inspecao_s == 33


@pytest.mark.parametrize("conteudo", [
    "{quebrado", "[1,2]", '{"tempo_limite_inspecao_s": -1}', '{"tempo_limite_inspecao_s": "x"}',
    '{"tempo_limite_inspecao_s": true}', '{"desconhecido": 5}',
])
def test_configuracoes_invalidas_usam_padrao(tmp_path, conteudo):
    p = tmp_path / "config.json"
    p.write_text(conteudo, encoding="utf-8")
    assert settings.carregar(p) == settings.Configuracoes()


def test_logs_idempotentes_e_com_acentos(tmp_path):
    configurar_logs(tmp_path)
    arquivo = configurar_logs(tmp_path)
    logger = logging.getLogger("aeroraw")
    logger.warning("conversão não concluída")
    nossos = [h for h in logger.handlers if h.get_name() == "aeroraw_arquivo"]
    assert len(nossos) == 1
    nossos[0].flush()
    assert arquivo.read_text(encoding="utf-8").count("conversão não concluída") == 1
    logger.removeHandler(nossos[0])
    nossos[0].close()


def test_exiftool_ausente(tmp_path):
    with pytest.raises(FalhaMetadados):
        metadata.executar_exiftool(["-ver"], executavel=tmp_path / "nao_existe.exe")


def test_argumento_com_quebra_de_linha_e_recusado():
    with pytest.raises(FalhaMetadados):
        metadata.executar_exiftool(["-ver", "a\n-execute"])


def test_exiftool_vendorizado_responde():
    assert Path(paths.caminho_exiftool()).is_file()
    assert metadata.executar_exiftool(["-ver"]).strip() == b"13.66"


def test_exiftool_ignora_as_variaveis_do_perl(monkeypatch, tmp_path):
    """Etapa 9 (medido): com PERL5LIB, o Perl do ExifTool carregava e EXECUTAVA um módulo de outra
    pasta; com PERL5OPT, toda chamada falhava. Contraprova: sem a limpeza do ambiente, este teste falha."""
    lib = tmp_path / "lib"
    lib.mkdir()
    marcador = tmp_path / "marcador.txt"
    (lib / "strict.pm").write_text(
        f'package strict; open(my $f, ">", "{marcador.as_posix()}"); print $f "x"; close $f;\n'
        "sub import {} sub unimport {} sub bits {0} 1;\n", encoding="ascii")
    monkeypatch.setenv("PERL5LIB", str(lib))
    monkeypatch.setenv("perllib", str(lib))  # o Windows não diferencia maiúsculas de minúsculas
    assert metadata.executar_exiftool(["-ver"]).strip() == b"13.66"
    assert not marcador.exists()
    monkeypatch.setenv("PERL5OPT", "-Mmodulo_que_nao_existe")
    assert metadata.executar_exiftool(["-ver"]).strip() == b"13.66"
    assert "PATH" in {k.upper() for k in metadata._ambiente_exiftool()}  # o resto do ambiente fica


def test_tempo_esgotado_nao_deixa_o_exiftool_rodando(tmp_path):
    """O exiftool.exe roda o perl.exe como filho; ao esgotar o tempo, os dois têm de terminar e a
    chamada tem de voltar no prazo (um filho vivo segurando a saída padrão a prenderia)."""
    import psutil

    alvo = tmp_path / "x.txt"
    alvo.write_text("x")
    pasta = str(paths.caminho_exiftool().parent).lower()
    inicio = time.time()
    with pytest.raises(FalhaMetadados) as erro:
        metadata.executar_exiftool(["-if", "sleep(30)", str(alvo)], tempo_limite=2)
    assert time.time() - inicio < 6 and "excedeu" in erro.value.detalhe
    time.sleep(0.5)
    restantes = []
    for p in psutil.process_iter(["exe", "create_time"]):
        if (p.info["exe"] or "").lower().startswith(pasta) and p.info["create_time"] >= inicio - 1:
            restantes.append(p.pid)
    assert restantes == []


@pytest.fixture(scope="module")
def pasta_no_preparo_do_modulo():
    return paths.pasta_dados()


def test_preparo_de_modulo_nao_usa_os_dados_reais(pasta_no_preparo_do_modulo, monkeypatch):
    monkeypatch.delenv("AERORAW_DADOS")
    assert pasta_no_preparo_do_modulo != paths.pasta_dados()
