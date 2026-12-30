-- Every table that belongs to a shop carries shop_id and a row-level security policy.
CREATE EXTENSION IF NOT EXISTS vector;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'desk_app') THEN CREATE ROLE desk_app NOLOGIN; END IF;
END $$;
GRANT desk_app TO CURRENT_USER;

CREATE TABLE IF NOT EXISTS shops (
  id text PRIMARY KEY, name text NOT NULL, refund_limit_cents int NOT NULL, return_window_days int NOT NULL);
CREATE TABLE IF NOT EXISTS customers (
  id text PRIMARY KEY, shop_id text NOT NULL REFERENCES shops, name text NOT NULL, email text NOT NULL);
CREATE TABLE IF NOT EXISTS products (
  shop_id text NOT NULL REFERENCES shops, sku text NOT NULL, family text NOT NULL, name text NOT NULL,
  price_cents int NOT NULL, stock int NOT NULL, PRIMARY KEY (shop_id, sku));
CREATE TABLE IF NOT EXISTS orders (
  id text PRIMARY KEY, shop_id text NOT NULL REFERENCES shops, customer_id text NOT NULL REFERENCES customers,
  status text NOT NULL CHECK (status IN ('processing','shipped','delivered','cancelled')),
  total_cents int NOT NULL, address text NOT NULL, placed_at timestamptz NOT NULL, delivered_at timestamptz,
  tracking_no text, payment_intent text);
CREATE TABLE IF NOT EXISTS order_items (
  id serial PRIMARY KEY, shop_id text NOT NULL, order_id text NOT NULL REFERENCES orders ON DELETE CASCADE,
  sku text NOT NULL, name text NOT NULL, qty int NOT NULL, price_cents int NOT NULL);

CREATE TABLE IF NOT EXISTS conversations (
  id text PRIMARY KEY, shop_id text NOT NULL, customer_id text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS events (
  id bigserial PRIMARY KEY, shop_id text NOT NULL, conversation_id text NOT NULL, type text NOT NULL,
  data jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS events_conversation ON events (conversation_id, id);
-- A customer's change waits here until the customer presses "yes".
CREATE TABLE IF NOT EXISTS actions (
  id text PRIMARY KEY, shop_id text NOT NULL, customer_id text NOT NULL, conversation_id text NOT NULL,
  order_id text NOT NULL REFERENCES orders, kind text NOT NULL, params jsonb NOT NULL, summary text NOT NULL,
  status text NOT NULL DEFAULT 'proposed', result jsonb, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS refunds (
  id text PRIMARY KEY, shop_id text NOT NULL, customer_id text NOT NULL, conversation_id text NOT NULL,
  order_id text NOT NULL REFERENCES orders, action_id text NOT NULL UNIQUE REFERENCES actions,
  amount_cents int NOT NULL CHECK (amount_cents > 0), reason text NOT NULL,
  status text NOT NULL CHECK (status IN ('pending_approval','approved','rejected','paid')),
  decided_by text, stripe_refund_id text, a2a_task_id text, a2a_context_id text,
  created_at timestamptz NOT NULL DEFAULT now(), paid_at timestamptz);
ALTER TABLE refunds ADD COLUMN IF NOT EXISTS stripe_status text;
CREATE TABLE IF NOT EXISTS tickets (
  id text PRIMARY KEY, shop_id text NOT NULL, customer_id text NOT NULL, conversation_id text NOT NULL,
  summary text NOT NULL, status text NOT NULL DEFAULT 'open', created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS notifications (
  id bigserial PRIMARY KEY, shop_id text NOT NULL, customer_id text NOT NULL, text text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now());
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS email_status text;
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS email_id text;
CREATE TABLE IF NOT EXISTS articles (
  id text PRIMARY KEY, shop_id text NOT NULL, title text NOT NULL, body text NOT NULL, embedding vector(512));
-- Work to do. Redis only carries the id; this table is what survives.
CREATE TABLE IF NOT EXISTS jobs (
  id text PRIMARY KEY, shop_id text NOT NULL, conversation_id text NOT NULL, customer_id text NOT NULL,
  kind text NOT NULL, payload jsonb NOT NULL, status text NOT NULL DEFAULT 'queued', attempts int NOT NULL DEFAULT 0,
  enqueued_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS jobs_open ON jobs (status, updated_at);

GRANT USAGE ON SCHEMA public TO desk_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO desk_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO desk_app;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['customers','products','orders','order_items','conversations','events','actions',
                           'refunds','tickets','notifications','articles','jobs'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS one_shop ON %I', t);
    EXECUTE format('CREATE POLICY one_shop ON %I TO desk_app USING (shop_id = current_setting(''app.shop'', true)) WITH CHECK (shop_id = current_setting(''app.shop'', true))', t);
  END LOOP;
END $$;
