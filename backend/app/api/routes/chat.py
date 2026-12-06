"""AI Research Chat REST API endpoints backed by Gemini and MCP tools."""

from fastapi import APIRouter, Query, Request

from backend.app.models.schemas import (
    ChatRequest,
    ChatResponse,
    ConversationDetailResponse,
    ConversationSummaryResponse,
)
from backend.app.services.gemini_mcp_adapter import GeminiMCPAdapter
from backend.app.services.repository import ChatRepository

router = APIRouter(prefix="/chat", tags=["AI Research Chat"])


def _get_chat_repo(request: Request) -> ChatRepository:
    return ChatRepository(request.app.state.settings.sqlite_db_path)


@router.post(
    "",
    response_model=ChatResponse,
    summary="Send a message to ResearchPilot AI with dynamic MCP tool calling",
)
async def chat_with_assistant(payload: ChatRequest, request: Request) -> ChatResponse:
    """Process a user research query using Gemini and real MCP tools."""
    settings = request.app.state.settings
    chat_repo = _get_chat_repo(request)
    mcp_client = getattr(request.app.state, "mcp_client", None)
    custom_generator = getattr(request.app.state, "gemini_generator", None)

    adapter = GeminiMCPAdapter(
        settings=settings,
        mcp_client=mcp_client,
        generator=custom_generator,
    )
    # Validate Gemini configuration before mutating conversation state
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

    result = await adapter.run_chat(
        user_message=payload.message,
        history=history,
        use_mcp_tools=payload.use_mcp_tools,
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
        model=result.model,
    )

    return ChatResponse(
        conversation_id=conversation_id,
        message_id=assistant_msg.id,
        reply=result.reply,
        model=result.model,
        tool_executions=result.tool_executions,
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
