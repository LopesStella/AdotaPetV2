-- 003 - Índices para as consultas mais frequentes.

-- ListAnimals(available_only=true)
CREATE INDEX IF NOT EXISTS ix_animais_available ON animais (available);

-- ListAdoptions(status_filter) ordenado por data
CREATE INDEX IF NOT EXISTS ix_adocoes_status_created ON adocoes (status, created_at DESC);

-- Garante no banco que um animal tenha no máximo UMA adoção aprovada
CREATE UNIQUE INDEX IF NOT EXISTS ux_adocoes_animal_aprovada
    ON adocoes (animal_id) WHERE status = 'aprovada';
