
import logging

from Backend.database.connection import SessionLocal
from Backend.memory.postgres_memory import PostgresMemory
from Backend.memory.redis_memory import RedisMemory
from Backend.memory.vector_memory import VectorMemory
from Backend.memory.memory_manager import MemoryManager

from Backend.services.context_builder import ContextBuilder
from Backend.utils.perf_timer import timed_step

from Backend.embeddings.embedding_provider import (
    get_embedding_service
)


logger = logging.getLogger(__name__)

RECENT_MESSAGE_LIMIT = 20
RAG_TOP_K = 5


# =========================================================
# CONVERSATION MEMORY AGENT
# =========================================================

def conversation_memory_agent(
    state,
    db_factory=SessionLocal,
    redis_factory=RedisMemory,
    embedding_factory=get_embedding_service,
    context_builder_factory=ContextBuilder,
):
    """
    Prepare conversation history, latest analysis,
    and RAG context for the chat LLM.

    Database operations are divided into separate
    short-lived sessions to reduce connection holding
    time under concurrent workloads.
    """

    user_id = state.get("user_id")
    session_id = state.get("session_id")
    query = state.get("query")

    # -----------------------------------------------------
    # Validate state
    # -----------------------------------------------------

    if user_id is None:
        raise ValueError(
            "conversation_memory_agent requires 'user_id'."
        )

    if session_id is None:
        raise ValueError(
            "conversation_memory_agent requires 'session_id'."
        )

    if query is None:
        raise ValueError(
            "conversation_memory_agent requires 'query'."
        )

    query = query.strip()

    if not query:
        raise ValueError(
            "conversation_memory_agent requires a non-empty query."
        )

    try:

        # =================================================
        # PHASE 1: DATABASE MEMORY OPERATIONS
        # =================================================

        db = db_factory()

        try:

            postgres_memory = PostgresMemory(
                db=db
            )

            # ---------------------------------------------
            # Save user message
            # ---------------------------------------------

            with timed_step(
                logger,
                "save_user_message",
                user_id=user_id,
                session_id=session_id,
            ):

                postgres_memory.save_message(
                    session_id=session_id,
                    user_id=user_id,
                    role="user",
                    content=query
                )



                db.commit()

            # ---------------------------------------------
            # Retrieve conversation history
            # ---------------------------------------------

            with timed_step(
                logger,
                "get_chat_history",
                user_id=user_id,
                session_id=session_id,
            ):

                history = postgres_memory.get_chat_history(
                    session_id=session_id,
                    user_id=user_id
                )

            recent_history = history[
                -RECENT_MESSAGE_LIMIT:
            ]

            # Convert ORM records to plain dictionaries
            # before closing the database session.

            conversation_history = [
                {
                    "role": message.role,
                    "content": message.content,
                    "created_at": message.created_at
                }
                for message in recent_history
            ]

            # ---------------------------------------------
            # Retrieve latest analysis
            # ---------------------------------------------

            with timed_step(
                logger,
                "get_latest_analysis",
                user_id=user_id,
                session_id=session_id,
            ):

                latest_analysis_record = (
                    postgres_memory.get_latest_analysis(
                        session_id=session_id,
                        user_id=user_id
                    )
                )

            if latest_analysis_record is not None:

                latest_analysis = {
                    "id": str(
                        latest_analysis_record.id
                    ),
                    "llm_report": (
                        latest_analysis_record.llm_report
                    ),
                    "created_at": (
                        latest_analysis_record.created_at
                    )
                }

            else:
                latest_analysis = None

        finally:

            # ---------------------------------------------
            # RELEASE DATABASE RESOURCES
            # ---------------------------------------------

            db.close()

        # No connection from Phase 1 is held beyond here.

        # =================================================
        # PHASE 2: INITIALIZE MEMORY SERVICES
        # =================================================

        with timed_step(
            logger,
            "memory_components_init",
            user_id=user_id,
            session_id=session_id,
        ):

            redis_memory = redis_factory()

            # Reuses cached BGE model.
            embedding_service = embedding_factory()

            context_builder = context_builder_factory()

        # =================================================
        # PHASE 3: VECTOR MEMORY RETRIEVAL
        # =================================================

        db = db_factory()

        try:

            postgres_memory = PostgresMemory(
                db=db
            )

            vector_memory = VectorMemory(
                db=db,
                embedding_service=embedding_service
            )

            memory_manager = MemoryManager(
                postgres_memory=postgres_memory,
                redis_memory=redis_memory,
                vector_memory=vector_memory
            )

            # ---------------------------------------------
            # Retrieve relevant context
            # ---------------------------------------------

            with timed_step(
                logger,
                "retrieve_context",
                user_id=user_id,
                session_id=session_id,
            ):

                contexts = memory_manager.retrieve_context(
                    user_id=user_id,
                    query=query,
                    session_id=session_id,
                    top_k=RAG_TOP_K
                )

            # ---------------------------------------------
            # Build LLM context
            # ---------------------------------------------

            with timed_step(
                logger,
                "build_context",
                user_id=user_id,
                session_id=session_id,
            ):

                retrieved_context = context_builder.build(
                    contexts
                )

        finally:

            # ---------------------------------------------
            # RELEASE VECTOR DATABASE SESSION
            # ---------------------------------------------

            db.close()

        # =================================================
        # RETURN PARTIAL LANGGRAPH STATE
        # =================================================

        return {
            "conversation_history": conversation_history,
            "latest_analysis": latest_analysis,
            "retrieved_context": retrieved_context,
        }

    except Exception:

        logger.exception(
            "Failed to prepare conversation memory "
            "for user=%s session=%s",
            user_id,
            session_id
        )

        raise


# =========================================================
# SAVE ASSISTANT RESPONSE AGENT
# =========================================================

def save_chat_response_agent(
    state,
    db_factory=SessionLocal
):
    """
    Persist the assistant's response using a
    short-lived database session.
    """

    user_id = state.get("user_id")
    session_id = state.get("session_id")
    response = state.get("chat_response")

    # -----------------------------------------------------
    # Validate state
    # -----------------------------------------------------

    if user_id is None:
        raise ValueError(
            "save_chat_response_agent requires 'user_id'."
        )

    if session_id is None:
        raise ValueError(
            "save_chat_response_agent requires 'session_id'."
        )

    if response is None:
        raise ValueError(
            "save_chat_response_agent requires "
            "'chat_response' in state."
        )

    response = response.strip()

    if not response:
        raise ValueError(
            "save_chat_response_agent received "
            "an empty chat response."
        )

    # -----------------------------------------------------
    # Open short-lived database session
    # -----------------------------------------------------

    db = db_factory()

    try:

        postgres_memory = PostgresMemory(
            db=db
        )

        with timed_step(
            logger,
            "save_assistant_message",
            user_id=user_id,
            session_id=session_id,
        ):

            postgres_memory.save_message(
                session_id=session_id,
                user_id=user_id,
                role="assistant",
                content=response
            )

            db.commit()

        return {}

    except Exception:

        db.rollback()

        logger.exception(
            "Failed to save assistant chat response "
            "for user=%s session=%s",
            user_id,
            session_id
        )

        raise

    finally:

        # Always release database resources.
        db.close()
