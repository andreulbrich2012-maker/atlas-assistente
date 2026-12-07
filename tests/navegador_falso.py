"""Faz o papel da pessoa no navegador nos testes: abre a URL de login (o servidor falso já
redireciona de volta com o código). Usado pela variável BROWSER."""
import sys
import urllib.request

urllib.request.urlopen(sys.argv[1], timeout=10).read()
