"""Código compartilhado entre Gateway e microsserviços.

- logging_config: logs estruturados (JSON) para o Cloud Logging.
- resilience:     retry com backoff exponencial + circuit breaker.
- grpc_client:    criação de canais gRPC (local ou Cloud Run com TLS).
- db:             criação do engine SQLAlchemy a partir de variáveis de ambiente.
"""
