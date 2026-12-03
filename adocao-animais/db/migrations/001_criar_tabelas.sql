-- 001 - Estrutura inicial do AdotaPet (PostgreSQL / Supabase / Cloud SQL)
-- Idempotente: pode ser executada sobre um banco que já tem as tabelas.

CREATE TABLE IF NOT EXISTS animais (
    id                      VARCHAR(36)   PRIMARY KEY,
    name                    VARCHAR(100)  NOT NULL,
    species                 VARCHAR(50)   NOT NULL,
    breed                   VARCHAR(100)  NOT NULL,
    age_years               INTEGER       NOT NULL,
    description             VARCHAR(2000) NOT NULL,
    available               BOOLEAN       NOT NULL DEFAULT TRUE,
    reservation_adoption_id VARCHAR(36)
);

CREATE TABLE IF NOT EXISTS adocoes (
    id            VARCHAR(36)  PRIMARY KEY,
    animal_id     VARCHAR(36)  NOT NULL,
    adopter_name  VARCHAR(120) NOT NULL,
    adopter_email VARCHAR(254) NOT NULL,
    status        VARCHAR(20)  NOT NULL DEFAULT 'pendente',
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_adocoes_animal_id     ON adocoes (animal_id);
CREATE INDEX IF NOT EXISTS ix_adocoes_adopter_email ON adocoes (adopter_email);
