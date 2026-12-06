"""AI Research Chat REST API endpoints backed by RAG, Gemini, and MCP tools."""

from fastapi import APIRouter, Query, Request

from backend.app.models.schemas import (
    ChatRequest,
    ChatResponse,
    ConversationDetailResponse,
    ConversationSummaryResponse,
    RetrievedChunkSchema,
)
from backend.app.services.embeddings import GeminiEmbeddingService
from backend.app.services.gemini_mcp_adapter import GeminiMCPAdapter
from backend.app.services.rag import RAGService
from backend.app.services.repository import ChatRepository
from backend.app.services.vector_store import ChromaVectorStore

router = APIRouter(prefix="/chat", tags=["AI Research Chat"])


def _get_chat_repo(request: Request) -> ChatRepository:
    return ChatRepository(request.app.state.settings.sqlite_db_path)


def _get_vector_store(request: Request) -> ChromaVectorStore:
    store = getattr(request.app.state, "vector_store", None)
    if store is None:
        settings = request.app.state.settings
        store = ChromaVectorStore(
            persist_directory=settings.resolved_vector_store_dir,
            collection_name=settings.chroma_collection_name,
        )
        request.app.state.vector_store = store
    return store


@router.post(
    "",
    response_model=ChatResponse,
    summary="Send a message to ResearchPilot AI with RAG retrieval and MCP tool calling",
)
async def chat_with_assistant(payload: ChatRequest, request: Request) -> ChatResponse:
    """Process a user research query using RAG over ChromaDB, Gemini, and real MCP tools."""
    settings = request.app.state.settings
    chat_repo = _get_chat_repo(request)
    mcp_client = getattr(request.app.state, "mcp_client", None)
    custom_generator = getattr(request.app.state, "gemini_generator", None)
    custom_embedding_client = getattr(request.app.state, "embedding_client", None)

    adapter = GeminiMCPAdapter(
        settings=settings,
        mcp_client=mcp_client,
        generator=custom_generator,
    )
    adapter._get_generator()

    if payload.conversation_id is not None:
        conversation = chat_repo.get_conversation(payload.conversation_id)
        conversation_id = conversation.id
        history = conversation.messages
    else:
        title = payload.message[:80].strip()
        created = chat_repo.create_conversation(
            project_id=payload.project_id,
            title=title,
        )
        conversation_id = created.id
        history = []

    rag_sources: list[RetrievedChunkSchema] = []
    rag_context: str | None = None
    if payload.use_rag:
        embedding_service = GeminiEmbeddingService(
            settings=settings,
            client=custom_embedding_client,
        )
        rag_service = RAGService(
            settings=settings,
            vector_store=_get_vector_store(request),
            embedding_service=embedding_service,
        )
        rag_result = await rag_service.retrieve_for_query(
            query=payload.message,
            paper_ids=payload.paper_ids,
            project_id=payload.project_id,
            top_k=payload.top_k,
        )
        rag_sources = rag_result.chunks
        rag_context = rag_result.context_block

    result = await adapter.run_chat(
        user_message=payload.message,
        history=history,
        use_mcp_tools=payload.use_mcp_tools,
        rag_context=rag_context,
    )

    chat_repo.add_message(
        conversation_id=conversation_id,
        role="user",
        content=payload.message,
    )
    assistant_msg = chat_repo.add_message(
        conversation_id=conversation_id,
        role="assistant",
        content=result.reply,
        tool_executions=result.tool_executions,
        rag_sources=rag_sources,
        model=result.model,
    )

    return ChatResponse(
        conversation_id=conversation_id,
        message_id=assistant_msg.id,
        reply=result.reply,
        model=result.model,
        tool_executions=result.tool_executions,
        rag_sources=rag_sources,
        rounds_used=result.rounds_used,
        discovered_tools_count=result.discovered_tools_count,
    )


@router.get(
    "/conversations",
    response_model=list[ConversationSummaryResponse],
    summary="List persisted chat conversations",
)
async def list_conversations(
    request: Request,
    project_id: int | None = Query(default=None, ge=1),
) -> list[ConversationSummaryResponse]:
    return _get_chat_repo(request).list_conversations(project_id=project_id)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Get a chat conversation and its message history",
)
async def get_conversation(
    conversation_id: int,
    request: Request,
) -> ConversationDetailResponse:
    return _get_chat_repo(request).get_conversation(conversation_id)
