"""Gera o hash Argon2 da senha do usuário de demonstração.

    python -m scripts.gerar_hash_senha
Copie o resultado para a variável DEMO_PASSWORD_HASH do serviço gateway.
"""

import getpass

from pwdlib import PasswordHash

senha = getpass.getpass("Senha do usuário de demonstração: ")
print(PasswordHash.recommended().hash(senha))
