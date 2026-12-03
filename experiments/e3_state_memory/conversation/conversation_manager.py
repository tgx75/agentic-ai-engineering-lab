"""Conversation lifecycle and ordered message operations."""

from datetime import datetime, timezone

from ..schemas.conversation_schema import Conversation, ConversationStatus
from ..schemas.message_schema import Message, MessageRole
from ..storage.database import Database
from ..storage.repositories import ConversationRepository, MessageRepository


class ConversationManager:
    def __init__(self, database: Database):
        self.database = database
        self.conversations = ConversationRepository(database)
        self.messages = MessageRepository(database)

    def create_conversation(self, title: str = "New Conversation", metadata: dict | None = None) -> Conversation:
        conversation = Conversation(title=title, metadata={} if metadata is None else metadata)
        return self.conversations.create(conversation)

    def get_conversation(self, conversation_id: str) -> Conversation | None:
        return self.conversations.get(conversation_id)

    def list_conversations(self) -> list[Conversation]:
        return self.conversations.list()

    def update_conversation(self, conversation_id: str, *, title: str | None = None,
                            metadata: dict | None = None) -> Conversation:
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT status, title, metadata_json FROM conversations WHERE conversation_id=?",
                (conversation_id,),
            ).fetchone()
            if row is None or row["status"] == ConversationStatus.DELETED.value:
                raise KeyError(conversation_id)
            if row["status"] != ConversationStatus.ACTIVE.value:
                raise ValueError(f"Conversation {conversation_id} is {row['status']} and read-only")
            new_title = row["title"] if title is None else title
            candidate_metadata = (
                self.database.load_json(row["metadata_json"])
                if metadata is None else metadata
            )
            validated = Conversation(
                conversation_id=conversation_id,
                title=new_title,
                status=ConversationStatus.ACTIVE,
                metadata=candidate_metadata,
            )
            metadata_json = self.database.dump_json(validated.metadata)
            updated_at = datetime.now(timezone.utc).isoformat()
            cursor = conn.execute(
                "UPDATE conversations SET title=?, metadata_json=?, updated_at=? "
                "WHERE conversation_id=? AND status='active'",
                (new_title, metadata_json, updated_at, conversation_id),
            )
            if cursor.rowcount != 1:
                raise KeyError(conversation_id)
        updated = self.conversations.get(conversation_id)
        if updated is None:
            raise KeyError(conversation_id)
        return updated

    def archive_conversation(self, conversation_id: str) -> Conversation:
        with self.database.transaction() as conn:
            row = conn.execute("SELECT status FROM conversations WHERE conversation_id=?", (conversation_id,)).fetchone()
            if row is None or row["status"] == ConversationStatus.DELETED.value:
                raise KeyError(conversation_id)
            if row["status"] == ConversationStatus.ACTIVE.value:
                cursor = conn.execute(
                    "UPDATE conversations SET status='archived', updated_at=? "
                    "WHERE conversation_id=? AND status='active'",
                    (datetime.now(timezone.utc).isoformat(), conversation_id),
                )
                if cursor.rowcount != 1:
                    raise KeyError(conversation_id)
        archived = self.conversations.get(conversation_id)
        if archived is None:
            raise KeyError(conversation_id)
        return archived

    def delete_conversation(self, conversation_id: str, *, physical: bool = False) -> bool:
        return self.conversations.delete(conversation_id, physical=physical)

    def restore_conversation(self, conversation_id: str) -> Conversation:
        with self.database.transaction() as conn:
            row = conn.execute("SELECT * FROM conversations WHERE conversation_id=?", (conversation_id,)).fetchone()
            if row is None or row["status"] == "deleted":
                raise KeyError(conversation_id)
            conn.execute("UPDATE conversations SET status='active', updated_at=? WHERE conversation_id=?",
                         (datetime.now(timezone.utc).isoformat(), conversation_id))
        restored = self.conversations.get(conversation_id)
        if restored is None:
            raise KeyError(f"Conversation {conversation_id} disappeared during restoration")
        return restored

    def add_message(self, conversation_id: str, role: MessageRole, content: str,
                    metadata: dict | None = None) -> Message:
        with self.database.transaction() as conn:
            conversation = conn.execute("SELECT status FROM conversations WHERE conversation_id=?", (conversation_id,)).fetchone()
            if conversation is None or conversation["status"] == "deleted": raise KeyError(conversation_id)
            if conversation["status"] == "archived":
                raise ValueError(f"Conversation {conversation_id} is archived and read-only")
            sequence = conn.execute("SELECT COALESCE(MAX(sequence_no)+1, 0) FROM messages WHERE conversation_id=?",
                                    (conversation_id,)).fetchone()[0]
            message = Message(conversation_id=conversation_id, sequence_no=sequence, role=role,
                              content=content, metadata={} if metadata is None else metadata)
            self.messages.add(message, conn=conn)
            conn.execute("UPDATE conversations SET updated_at=? WHERE conversation_id=?",
                         (datetime.now(timezone.utc).isoformat(), conversation_id))
        return message

    def get_messages(self, conversation_id: str) -> list[Message]:
        return self.messages.list_for_conversation(conversation_id)

    def get_recent_messages(self, conversation_id: str, limit: int = 10) -> list[Message]:
        if limit < 0: raise ValueError("limit must be non-negative")
        if limit == 0: return []
        return self.messages.list_for_conversation(conversation_id, limit=limit)
