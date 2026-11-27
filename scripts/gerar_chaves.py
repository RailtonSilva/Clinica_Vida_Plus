"""Gera as chaves secretas do sistema. Rode: python scripts/gerar_chaves.py

Copie o resultado para o .env (desenvolvimento) e para a Vercel (produção).
Use chaves DIFERENTES em cada ambiente e guarde uma cópia em local seguro:
se a CHAVE_CRIPTOGRAFIA for perdida, os dados criptografados não podem ser lidos.
"""

import base64
import os
import secrets

print(f"CHAVE_CRIPTOGRAFIA={base64.urlsafe_b64encode(os.urandom(32)).decode()}")
print(f"CHAVE_INDICE={base64.urlsafe_b64encode(os.urandom(32)).decode()}")
print(f"SEGREDO_SESSAO={secrets.token_urlsafe(48)}")
