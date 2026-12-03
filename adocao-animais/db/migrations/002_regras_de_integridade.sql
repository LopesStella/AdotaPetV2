-- 002 - Regras de integridade no próprio banco (defesa em profundidade).
-- NOT VALID: vale para novas linhas sem bloquear dados antigos.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_animais_species') THEN
        ALTER TABLE animais
            ADD CONSTRAINT ck_animais_species CHECK (species IN ('cachorro', 'gato')) NOT VALID;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_animais_age') THEN
        ALTER TABLE animais
            ADD CONSTRAINT ck_animais_age CHECK (age_years >= 0) NOT VALID;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_adocoes_status') THEN
        ALTER TABLE adocoes
            ADD CONSTRAINT ck_adocoes_status
            CHECK (status IN ('pendente', 'aprovada', 'rejeitada')) NOT VALID;
    END IF;
END
$$;
