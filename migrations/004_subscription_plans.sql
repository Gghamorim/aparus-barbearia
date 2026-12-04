CREATE TABLE IF NOT EXISTS subscription_plans (
 id TEXT PRIMARY KEY,
 name TEXT NOT NULL,
 monthly_price_cents INTEGER NOT NULL CHECK (monthly_price_cents >= 0)
);

INSERT OR IGNORE INTO subscription_plans (id, name, monthly_price_cents)
VALUES ('plano-mensal', 'Plano mensal', 9999);
