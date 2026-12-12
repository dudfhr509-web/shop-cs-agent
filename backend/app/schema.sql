PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('owner','staff')),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  phone TEXT NOT NULL,
  talktalk_id TEXT UNIQUE,
  store_account_id TEXT UNIQUE,
  zip TEXT NOT NULL,
  address1 TEXT NOT NULL,
  address2 TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sku_code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  category TEXT NOT NULL CHECK (category IN ('storage','wood','ceramic','bath')),
  price INTEGER NOT NULL,
  spec_json TEXT NOT NULL DEFAULT '{}',
  description TEXT NOT NULL DEFAULT '',
  is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS product_options (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id INTEGER NOT NULL REFERENCES products(id),
  name TEXT NOT NULL,
  extra_price INTEGER NOT NULL DEFAULT 0,
  stock INTEGER NOT NULL DEFAULT 0,
  restock_note TEXT
);

CREATE TABLE IF NOT EXISTS faqs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id INTEGER REFERENCES products(id),
  question TEXT NOT NULL,
  answer TEXT NOT NULL,
  keywords TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_no TEXT NOT NULL UNIQUE,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  status TEXT NOT NULL CHECK (status IN ('paid','preparing','packed','shipped','delivered','cancelled')),
  items_total INTEGER NOT NULL,
  shipping_fee INTEGER NOT NULL DEFAULT 0,
  remote_area_fee INTEGER NOT NULL DEFAULT 0,
  total_amount INTEGER NOT NULL,
  recipient_name TEXT NOT NULL,
  recipient_phone TEXT NOT NULL,
  zip TEXT NOT NULL,
  address1 TEXT NOT NULL,
  address2 TEXT NOT NULL DEFAULT '',
  is_remote_area INTEGER NOT NULL DEFAULT 0,
  relabel_required INTEGER NOT NULL DEFAULT 0,
  paid_at TEXT NOT NULL,
  packed_at TEXT,
  shipped_at TEXT,
  delivered_at TEXT,
  cancelled_at TEXT,
  cancel_reason TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS order_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER NOT NULL REFERENCES orders(id),
  product_id INTEGER NOT NULL REFERENCES products(id),
  option_id INTEGER NOT NULL REFERENCES product_options(id),
  product_name TEXT NOT NULL,
  option_name TEXT NOT NULL,
  unit_price INTEGER NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  line_total INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS shipments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
  carrier TEXT NOT NULL DEFAULT '한빛택배',
  tracking_no TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL CHECK (status IN ('ready','in_transit','out_for_delivery','delivered')),
  current_location TEXT NOT NULL DEFAULT '',
  last_event_at TEXT NOT NULL,
  estimated_delivery_date TEXT,
  address_change_status TEXT NOT NULL DEFAULT 'none' CHECK (address_change_status IN ('none','requested')),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shipment_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shipment_id INTEGER NOT NULL REFERENCES shipments(id),
  occurred_at TEXT NOT NULL,
  location TEXT NOT NULL,
  description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inquiries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  order_id INTEGER REFERENCES orders(id),
  parent_inquiry_id INTEGER REFERENCES inquiries(id),
  channel TEXT NOT NULL CHECK (channel IN ('talktalk','qna','phone')),
  body TEXT NOT NULL,
  has_attachment INTEGER NOT NULL DEFAULT 0,
  attachment_note TEXT,
  inquiry_type TEXT CHECK (inquiry_type IN ('Q-01','Q-02','Q-03','Q-04','Q-05','Q-06','Q-07')),
  status TEXT NOT NULL DEFAULT 'received' CHECK (status IN ('received','processing','answered','in_progress','awaiting_approval','needs_human','closed')),
  risk_flags_json TEXT NOT NULL DEFAULT '[]',
  risk_matches_json TEXT NOT NULL DEFAULT '[]',
  clarification_count INTEGER NOT NULL DEFAULT 0,
  received_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  closed_at TEXT
);

CREATE TABLE IF NOT EXISTS inquiry_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  inquiry_id INTEGER NOT NULL REFERENCES inquiries(id),
  actor TEXT NOT NULL CHECK (actor IN ('agent','seller','executor','monitor','system','assistant')),
  actor_name TEXT,
  action TEXT NOT NULL CHECK (action IN ('tool_call','status_change','note','message_sent','message_blocked','approval_created','approval_decided','executed','run_started','run_finished')),
  tool_name TEXT,
  summary TEXT NOT NULL,
  detail_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS return_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  return_no TEXT NOT NULL UNIQUE,
  order_id INTEGER NOT NULL REFERENCES orders(id),
  inquiry_id INTEGER REFERENCES inquiries(id),
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  kind TEXT NOT NULL CHECK (kind IN ('return','exchange')),
  reason TEXT NOT NULL CHECK (reason IN ('change_of_mind','defective','damaged','wrong_item','unclear')),
  customer_note TEXT,
  status TEXT NOT NULL CHECK (status IN ('pending_approval','requested','pickup_scheduled','picked_up','inspected','refund_pending','completed','rejected','cancelled')),
  fee_payer TEXT CHECK (fee_payer IN ('customer','seller')),
  return_shipping_fee INTEGER NOT NULL DEFAULT 0,
  exchange_option_id INTEGER REFERENCES product_options(id),
  pickup_date TEXT,
  pickup_tracking_no TEXT,
  picked_up_at TEXT,
  inspection_result TEXT CHECK (inspection_result IN ('ok','defect_confirmed','customer_damage')),
  inspection_note TEXT,
  inspected_at TEXT,
  refund_amount INTEGER,
  created_by TEXT NOT NULL CHECK (created_by IN ('agent','executor','seller')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS return_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  return_id INTEGER NOT NULL REFERENCES return_requests(id),
  order_item_id INTEGER NOT NULL REFERENCES order_items(id),
  quantity INTEGER NOT NULL CHECK (quantity > 0)
);

CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK (kind IN ('AP-01','AP-02','AP-03','AP-04','AP-05','AP-06')),
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','stale','failed')),
  inquiry_id INTEGER REFERENCES inquiries(id),
  order_id INTEGER REFERENCES orders(id),
  return_id INTEGER REFERENCES return_requests(id),
  title TEXT NOT NULL,
  summary TEXT NOT NULL,
  evidence_json TEXT NOT NULL DEFAULT '{}',
  action_json TEXT NOT NULL DEFAULT '{}',
  draft_reply TEXT NOT NULL DEFAULT '',
  warnings_json TEXT NOT NULL DEFAULT '[]',
  expected_state_json TEXT NOT NULL DEFAULT '{}',
  created_by TEXT NOT NULL CHECK (created_by IN ('agent','system','monitor')),
  origin TEXT NOT NULL DEFAULT 'agent' CHECK (origin IN ('agent','assistant','system','monitor')),
  requested_by INTEGER REFERENCES users(id),
  request_text TEXT,
  assistant_turn_id INTEGER REFERENCES assistant_turns(id),
  decision TEXT CHECK (decision IN ('approve','reject')),
  edits_json TEXT,
  reject_reason TEXT,
  decision_note TEXT,
  decided_by INTEGER REFERENCES users(id),
  decided_at TEXT,
  execution_result_json TEXT,
  reminded_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS refunds (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  return_id INTEGER NOT NULL REFERENCES return_requests(id),
  order_id INTEGER NOT NULL REFERENCES orders(id),
  approval_id INTEGER NOT NULL UNIQUE REFERENCES approvals(id),
  amount INTEGER NOT NULL CHECK (amount >= 0),
  breakdown_json TEXT NOT NULL DEFAULT '{}',
  executed_by INTEGER NOT NULL REFERENCES users(id),
  executed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  inquiry_id INTEGER REFERENCES inquiries(id),
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  kind TEXT NOT NULL CHECK (kind IN ('reply','sms')),
  channel TEXT NOT NULL CHECK (channel IN ('talktalk','qna','phone','sms')),
  purpose TEXT NOT NULL DEFAULT 'answer' CHECK (purpose IN ('answer','clarify','notice')),
  template_id TEXT,
  body TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('sent','blocked')),
  blocked_reasons_json TEXT NOT NULL DEFAULT '[]',
  sent_by TEXT NOT NULL CHECK (sent_by IN ('agent','executor','seller')),
  approval_id INTEGER REFERENCES approvals(id),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK (kind IN ('seller_alert','needs_human','agent_failed','agent_paused','relabel_required','packed_cancelled','shipping_delay','shipment_stuck','pickup_missing','pickup_overdue','cutoff_summary','approval_reminder')),
  severity TEXT NOT NULL DEFAULT 'info' CHECK (severity IN ('info','warn','critical')),
  title TEXT NOT NULL,
  body TEXT NOT NULL DEFAULT '',
  inquiry_id INTEGER REFERENCES inquiries(id),
  order_id INTEGER REFERENCES orders(id),
  approval_id INTEGER REFERENCES approvals(id),
  return_id INTEGER REFERENCES return_requests(id),
  created_by TEXT NOT NULL CHECK (created_by IN ('agent','monitor','system')),
  dedupe_key TEXT UNIQUE,
  is_read INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  inquiry_id INTEGER NOT NULL REFERENCES inquiries(id),
  trigger TEXT NOT NULL CHECK (trigger IN ('auto','reprocess')),
  status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','succeeded','failed','skipped')),
  fake_mode INTEGER NOT NULL DEFAULT 0,
  llm_calls INTEGER NOT NULL DEFAULT 0,
  models_used TEXT,
  final_message TEXT,
  error_code TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS tool_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER REFERENCES agent_runs(id),
  inquiry_id INTEGER REFERENCES inquiries(id),
  turn_id INTEGER REFERENCES assistant_turns(id),
  source TEXT NOT NULL DEFAULT 'agent' CHECK (source IN ('agent','prefetch')),
  tool_name TEXT NOT NULL,
  args_json TEXT NOT NULL DEFAULT '{}',
  ok INTEGER NOT NULL,
  result_json TEXT NOT NULL DEFAULT '{}',
  error_code TEXT,
  duration_ms INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  CHECK ((inquiry_id IS NULL) <> (turn_id IS NULL))
);

CREATE TABLE IF NOT EXISTS llm_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  agent TEXT NOT NULL DEFAULT 'A-01' CHECK (agent IN ('A-01','A-04','A-05')),
  is_reserve INTEGER NOT NULL DEFAULT 0,
  run_id INTEGER REFERENCES agent_runs(id),
  inquiry_id INTEGER REFERENCES inquiries(id),
  turn_id INTEGER REFERENCES assistant_turns(id),
  user_id INTEGER REFERENCES users(id),
  model TEXT NOT NULL,
  provider TEXT NOT NULL DEFAULT 'openrouter' CHECK (provider IN ('openrouter','custom')),
  kst_date TEXT NOT NULL,
  result TEXT NOT NULL DEFAULT 'reserved' CHECK (result IN ('reserved','ok','error','rate_limited')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assistant_conversations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL,
  last_turn_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assistant_turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conversation_id INTEGER NOT NULL REFERENCES assistant_conversations(id),
  user_id INTEGER NOT NULL REFERENCES users(id),
  role TEXT NOT NULL CHECK (role IN ('owner','staff')),
  message TEXT NOT NULL,
  page_context_json TEXT,
  request_detected INTEGER NOT NULL DEFAULT 0,
  mode TEXT NOT NULL CHECK (mode IN ('llm','fake','rule')),
  status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','succeeded','failed')),
  llm_calls INTEGER NOT NULL DEFAULT 0,
  tool_call_count INTEGER NOT NULL DEFAULT 0,
  models_used TEXT,
  answer TEXT,
  raw_answer TEXT,
  actions_json TEXT NOT NULL DEFAULT '[]',
  risk_badge INTEGER NOT NULL DEFAULT 0,
  approval_id INTEGER REFERENCES approvals(id),
  error_code TEXT,
  error_message TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS assistant_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  turn_id INTEGER NOT NULL REFERENCES assistant_turns(id),
  seq INTEGER NOT NULL,
  type TEXT NOT NULL CHECK (type IN ('turn_started','step','approval_created','answer','actions','error','turn_done')),
  data_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  UNIQUE (turn_id, seq)
);

CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_inquiries_status ON inquiries(status);
CREATE INDEX IF NOT EXISTS idx_inquiries_customer ON inquiries(customer_id);
CREATE INDEX IF NOT EXISTS idx_inquiry_logs_inquiry ON inquiry_logs(inquiry_id);
CREATE INDEX IF NOT EXISTS idx_messages_inquiry ON messages(inquiry_id);
CREATE INDEX IF NOT EXISTS idx_returns_order ON return_requests(order_id);
CREATE INDEX IF NOT EXISTS idx_returns_status ON return_requests(status);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);
CREATE UNIQUE INDEX IF NOT EXISTS uq_approvals_pending ON approvals(inquiry_id, kind) WHERE status = 'pending';
CREATE UNIQUE INDEX IF NOT EXISTS uq_approvals_pending_order ON approvals(order_id, kind) WHERE status = 'pending' AND inquiry_id IS NULL;
CREATE INDEX IF NOT EXISTS idx_notifications_read ON notifications(is_read);
CREATE INDEX IF NOT EXISTS idx_tool_calls_inquiry ON tool_calls(inquiry_id);
CREATE INDEX IF NOT EXISTS idx_llm_calls_date ON llm_calls(kst_date);
CREATE INDEX IF NOT EXISTS idx_agent_runs_inquiry ON agent_runs(inquiry_id);
CREATE INDEX IF NOT EXISTS idx_tool_calls_turn ON tool_calls(turn_id);
CREATE INDEX IF NOT EXISTS idx_assistant_turns_user ON assistant_turns(user_id, status);
