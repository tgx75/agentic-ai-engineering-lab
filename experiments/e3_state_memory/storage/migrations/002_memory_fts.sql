CREATE VIRTUAL TABLE memories_fts USING fts5(
  memory_id UNINDEXED,
  content,
  tokenize='trigram'
);

INSERT INTO memories_fts(memory_id, content)
SELECT memory_id, content FROM memories WHERE status != 'deleted';

CREATE TRIGGER memories_fts_insert AFTER INSERT ON memories
WHEN new.status != 'deleted'
BEGIN
  INSERT INTO memories_fts(memory_id, content) VALUES (new.memory_id, new.content);
END;

CREATE TRIGGER memories_fts_update AFTER UPDATE OF memory_id, content, status ON memories
BEGIN
  DELETE FROM memories_fts WHERE memory_id = old.memory_id;
  INSERT INTO memories_fts(memory_id, content)
  SELECT new.memory_id, new.content WHERE new.status != 'deleted';
END;

CREATE TRIGGER memories_fts_delete AFTER DELETE ON memories
BEGIN
  DELETE FROM memories_fts WHERE memory_id = old.memory_id;
END;
