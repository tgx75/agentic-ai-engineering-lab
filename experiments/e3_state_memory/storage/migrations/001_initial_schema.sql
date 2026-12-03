CREATE TABLE conversations (
  conversation_id TEXT PRIMARY KEY, title TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('active','archived','deleted')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, metadata_json TEXT NOT NULL
);
CREATE INDEX idx_conversations_updated ON conversations(updated_at DESC);

CREATE TABLE messages (
  message_id TEXT PRIMARY KEY,
  conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
  sequence_no INTEGER NOT NULL CHECK(sequence_no >= 0), role TEXT NOT NULL,
  content TEXT NOT NULL, timestamp TEXT NOT NULL, metadata_json TEXT NOT NULL,
  UNIQUE(conversation_id, sequence_no), UNIQUE(message_id, conversation_id)
);
CREATE INDEX idx_messages_conversation_order ON messages(conversation_id, sequence_no);

CREATE TABLE memories (
  memory_id TEXT PRIMARY KEY,
  scope_type TEXT NOT NULL CHECK(scope_type IN ('user','project','conversation','task')),
  scope_id TEXT NOT NULL, memory_type TEXT NOT NULL, content TEXT NOT NULL,
  confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
  status TEXT NOT NULL CHECK(status IN ('active','archived','deleted')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, expires_at TEXT,
  metadata_json TEXT NOT NULL
);
CREATE INDEX idx_memories_scope_status ON memories(scope_type, scope_id, status);

CREATE TABLE memory_sources (
  memory_id TEXT NOT NULL REFERENCES memories(memory_id) ON DELETE CASCADE,
  conversation_id TEXT NOT NULL,
  message_id TEXT NOT NULL,
  excerpt TEXT, created_at TEXT NOT NULL,
  PRIMARY KEY(memory_id, message_id),
  FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE,
  FOREIGN KEY(message_id, conversation_id) REFERENCES messages(message_id, conversation_id) ON DELETE CASCADE
);
CREATE INDEX idx_memory_sources_message ON memory_sources(message_id);

CREATE TABLE execution_links (
  execution_link_id TEXT PRIMARY KEY,
  conversation_id TEXT NOT NULL,
  message_id TEXT NOT NULL,
  plan_id TEXT NOT NULL, trace_id TEXT NOT NULL, status TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(plan_id, trace_id),
  FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE,
  FOREIGN KEY(message_id, conversation_id) REFERENCES messages(message_id, conversation_id) ON DELETE CASCADE
);
CREATE INDEX idx_execution_links_conversation ON execution_links(conversation_id, created_at DESC);
