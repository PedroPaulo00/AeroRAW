"""Avaliação de fotos por IA local (D-46). Opcional e desligada por padrão.

- ``endereco``: aceita só endereços deste computador;
- ``prompt``: o texto de sistema obrigatório e o formato pedido;
- ``resultado``: conferência da resposta (dado de fora) e nota geral calculada aqui;
- ``cliente``: conversa com o servidor local (Ollama ou compatível com a API da OpenAI);
- ``armazenamento``: resultados guardados na pasta de dados do programa.

O que roda no processo de trabalho fica em ``jobs/avaliacao.py``. Importar este pacote não abre
conexão alguma: só ``cliente`` usa a rede, e apenas em 127.0.0.1 ou ::1.
"""
