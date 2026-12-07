"""Tests for AI chat research formatting, Markdown normalization, and livestock biosensor RAG."""

import math
import re
import sys
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from google.genai import types
import pymupdf
import pytest

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.models.schemas import RetrievedChunkSchema
from backend.app.services.gemini_mcp_adapter import (
    _SYSTEM_INSTRUCTION,
    normalize_markdown_reply,
)
from backend.app.services.rag import format_rag_context


def _has_real_gemini_key() -> bool:
    settings = Settings()
    key = (settings.gemini_api_key or "").strip()
    return bool(key) and key != "your_gemini_api_key_here"


def _create_livestock_biosensor_review_pdf() -> bytes:
    """Build a 4-page livestock biosensor review paper PDF with explicit page citations."""
    doc = pymupdf.open()
    doc.set_metadata(
        {
            "title": "Biosensors for Precision Livestock Farming: A Technical Review",
            "author": "Ananya Sharma, Rohan Patel",
        }
    )

    pages = [
        (
            "Biosensors for Precision Livestock Farming: A Technical Review\n"
            "Abstract\n"
            "Continuous physiological and metabolic monitoring in dairy cattle and swine relies on\n"
            "wearable and implantable biosensors for stress, estrus, and subacute ruminal acidosis (SARA).\n"
            "1. Introduction\n"
            "Traditional blood sampling induces acute handling stress that elevates baseline cortisol\n"
            "by up to 42%. Non-invasive salivary, sweat, and intraruminal biosensors enable real-time\n"
            "herd health surveillance across commercial farms.\n"
        ),
        (
            "2. Sensing Methodologies and Telemetry\n"
            "Electrochemical Impedance Spectroscopy (EIS) quantifies target binding at screen-printed\n"
            "carbon electrodes functionalized with anti-cortisol DNA aptamers, measuring charge-transfer\n"
            "resistance shifts in saliva samples.\n"
            "Wearable intraruminal boluses encapsulate Ion-Sensitive Field-Effect Transistors (ISFETs)\n"
            "for continuous rumen pH and core temperature sensing.\n"
            "Optical Surface Plasmon Resonance (SPR) chips monitor progesterone dynamics in milk.\n"
            "Sensor nodes transmit packets via 433 MHz LoRaWAN (up to 3.2 km range) and BLE telemetry.\n"
        ),
        (
            "3. Comparative Sensor Performance\n"
            "Quantitative evaluation across livestock biosensor platforms demonstrates distinct trade-offs:\n"
            "- Graphene-FET Cortisol Sensor: Target salivary cortisol, limit of detection (LOD) 0.05 ng/mL,\n"
            "  response time 12 s, dynamic range 0.05 to 50 ng/mL.\n"
            "- Screen-Printed Au-Aptasensor: Target cortisol, LOD 0.20 ng/mL, sensitivity 4.8 uA/decade.\n"
            "- Rumen ISFET Bolus: Target rumen pH, measurement range 4.0 to 8.5 pH, accuracy +/-0.08 pH,\n"
            "  operational battery life 180 days.\n"
            "- SPR Immunosensor: Target milk progesterone, LOD 0.35 ng/mL, baseline drift 1.2% per day.\n"
        ),
        (
            "4. Research Gaps, Limitations, and Future Work\n"
            "Current Limitations and Research Gaps:\n"
            "1) Severe protein and microbial biofouling degrades electrode sensitivity in rumen fluid after 14 to 30 days.\n"
            "2) Motion artifacts during cattle grazing corrupt EIS spectra at frequencies below 10 Hz.\n"
            "3) Temperature and salivary ionic strength cross-sensitivity causes calibration drift.\n"
            "4) High unit fabrication cost above $18 per disposable patch limits smallholder farm adoption.\n"
            "Proposed Future Work:\n"
            "1) Zwitterionic antifouling polymer coatings to extend operational lifespan beyond 90 days.\n"
            "2) Glucose/lactate enzymatic biofuel cells for battery-free continuous ear-tag operation.\n"
            "3) Edge tinyML multi-sensor fusion combining accelerometry with electrochemical signals.\n"
            "4) Standardized multi-farm longitudinal trials across diverse climates.\n"
        ),
    ]

    for text in pages:
        page = doc.new_page()
        page.insert_text((56, 64), text, fontsize=10.5)

    data = doc.tobytes()
    doc.close()
    return data


def _livestock_vector(text: str) -> list[float]:
    lower = text.lower()
    vec = [
        1.0 if ("eis" in lower or "methodology" in lower or "telemetry" in lower) else 0.1,
        1.0 if ("graphene" in lower or "lod" in lower or "isfet" in lower) else 0.1,
        1.0 if ("biofouling" in lower or "gaps" in lower or "future" in lower) else 0.1,
        0.2,
    ]
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec]


class _FakeLivestockEmbeddingClient:
    async def embed_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.EmbedContentConfig | None = None,
    ) -> Any:
        items = [SimpleNamespace(values=_livestock_vector(str(text))) for text in contents]
        return SimpleNamespace(embeddings=items)


class _FakeEscapedMarkdownGenerator:
    async def generate_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.GenerateContentConfig | None = None,
    ) -> Any:
        reply = (
            "\\#\\# Methodology Overview\n\n"
            "1. \\*\\*Electrochemical Impedance Spectroscopy (EIS)\\*\\*: "
            "Quantifies target binding at aptamer-modified electrodes "
            "(Biosensors for Precision Livestock Farming: A Technical Review, p. 2)."
        )
        part = types.Part.from_text(text=reply)
        return SimpleNamespace(
            function_calls=[],
            candidates=[SimpleNamespace(content=types.Content(role="model", parts=[part]))],
            text=reply,
        )


# ---------------------------------------------------------------------------
# Deterministic Unit Tests (always run)
# ---------------------------------------------------------------------------


def test_normalize_markdown_reply_unescapes_prose_and_preserves_code_and_math():
    raw = (
        "\\#\\# Methodology\n\n\n"
        "\\*\\*Graphene-FET\\*\\* sensors achieve \\*high\\* specificity.\n"
        "\\| Sensor \\| LOD \\|\n"
        "Inline code `\\*\\*keep_escaped\\*\\*` and math $LOD = 3\\sigma / m$.\n\n"
        "```python\n"
        'escaped = "\\*\\*not_touched\\*\\*"\n'
        "```"
    )
    cleaned = normalize_markdown_reply(raw)
    assert "## Methodology" in cleaned
    assert "**Graphene-FET** sensors achieve *high* specificity." in cleaned
    assert "| Sensor | LOD |" in cleaned
    assert "`\\*\\*keep_escaped\\*\\*`" in cleaned
    assert "$LOD = 3\\sigma / m$" in cleaned
    assert 'escaped = "\\*\\*not_touched\\*\\*"' in cleaned
    assert "\n\n\n" not in cleaned


def test_system_prompt_and_rag_context_include_research_formatting_templates():
    for required_phrase in (
        "##",
        "numbered sections",
        "bullet points",
        "Markdown tables only when comparing",
        "(Paper Title, p. 3)",
        "Methodology questions",
        "Sensor questions",
        "Research gap questions",
        "Identified Research Gaps",
        "Suggested Future Work",
        "Paper comparison",
        "Summary questions",
    ):
        assert required_phrase in _SYSTEM_INSTRUCTION

    chunks = [
        RetrievedChunkSchema(
            paper_id=1,
            paper_title="Livestock Biosensors Review",
            page_number=3,
            chunk_index=0,
            excerpt="Graphene-FET achieved LOD 0.05 ng/mL.",
            similarity_score=0.91,
        )
    ]
    ctx = format_rag_context(chunks, filtered_by_selection=True)
    assert ctx is not None
    assert 'Source 1 | Paper: "Livestock Biosensors Review" (paper_id=1) | Page: 3' in ctx
    assert "Markdown headings" in ctx
    assert "(Paper Title, p. 2)" in ctx


def test_chat_endpoint_unescapes_reply_and_keeps_sources_separate(tmp_path):
    db_path = tmp_path / "chat_fmt.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        upload_dir=str(tmp_path / "uploads"),
        vector_store_dir=str(tmp_path / "vectors"),
        chroma_collection_name="livestock_mock_fmt",
        mcp_python_executable=sys.executable,
        mcp_auto_connect=True,
        gemini_api_key="test-key",
        gemini_model="gemini-3.5-flash-lite",
        gemini_embedding_model="gemini-embedding-001",
    )
    app = create_app(settings=settings)
    app.state.embedding_client = _FakeLivestockEmbeddingClient()
    app.state.gemini_generator = _FakeEscapedMarkdownGenerator()
    pdf_bytes = _create_livestock_biosensor_review_pdf()

    with TestClient(app) as client:
        up = client.post(
            "/api/papers/upload",
            files=[("files", ("livestock_review.pdf", pdf_bytes, "application/pdf"))],
        )
        assert up.status_code in (200, 201), up.text
        paper_id = up.json()["uploaded"][0]["id"]

        proc = client.post(f"/api/papers/{paper_id}/process")
        assert proc.status_code == 200, proc.text
        assert proc.json()["paper"]["processing_status"] == "completed"

        res = client.post(
            "/api/chat",
            json={
                "message": "Explain the EIS sensing methodology.",
                "use_rag": True,
                "use_mcp_tools": False,
                "paper_ids": [paper_id],
                "top_k": 3,
            },
        )
        assert res.status_code == 200, res.text
        payload = res.json()
        assert "\\*\\*" not in payload["reply"]
        assert "\\#\\#" not in payload["reply"]
        assert "## Methodology Overview" in payload["reply"]
        assert "**Electrochemical Impedance Spectroscopy (EIS)**" in payload["reply"]
        assert "(Biosensors for Precision Livestock Farming: A Technical Review, p. 2)" in payload["reply"]
        assert len(payload["rag_sources"]) >= 1
        first_src = payload["rag_sources"][0]
        assert first_src["paper_title"] == "Biosensors for Precision Livestock Farming: A Technical Review"
        assert 1 <= first_src["page_number"] <= 4
        assert 0.0 <= first_src["similarity_score"] <= 1.0


# ---------------------------------------------------------------------------
# Live Multi-Page Livestock Biosensor Review Paper Integration Test
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not _has_real_gemini_key(),
    reason="GEMINI_API_KEY is not configured for live livestock biosensor RAG chat tests.",
)
def test_live_livestock_biosensor_review_chat_formatting(tmp_path):
    base_settings = Settings()
    db_path = tmp_path / "livestock_live.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        upload_dir=str(tmp_path / "uploads"),
        vector_store_dir=str(tmp_path / "vectors"),
        chroma_collection_name="livestock_live_collection",
        mcp_python_executable=sys.executable,
        mcp_auto_connect=True,
        gemini_api_key=base_settings.gemini_api_key,
        gemini_model="gemini-3.5-flash-lite",
        gemini_embedding_model="gemini-embedding-001",
    )
    app = create_app(settings=settings)
    pdf_bytes = _create_livestock_biosensor_review_pdf()

    with TestClient(app) as client:
        upload = client.post(
            "/api/papers/upload",
            files=[
                (
                    "files",
                    (
                        "livestock_biosensor_review.pdf",
                        pdf_bytes,
                        "application/pdf",
                    ),
                )
            ],
        )
        assert upload.status_code in (200, 201), upload.text
        paper_id = upload.json()["uploaded"][0]["id"]

        proc = client.post(f"/api/papers/{paper_id}/process")
        assert proc.status_code == 200, proc.text
        assert proc.json()["paper"]["processing_status"] == "completed"
        assert proc.json()["paper"]["total_pages"] == 4

        queries = [
            (
                "methodology",
                "Explain the sensing methodologies and telemetry mechanisms described in this livestock biosensor review paper.",
                ("EIS", "ISFET", "433", "LoRaWAN"),
            ),
            (
                "comparison",
                "Compare all the livestock biosensors evaluated in this paper in a table with target analytes, limits of detection, and performance metrics.",
                ("Graphene-FET", "0.05", "ISFET"),
            ),
            (
                "gaps_future",
                "Clearly distinguish the current research gaps and limitations from the proposed future work in livestock biosensing.",
                ("biofouling", "zwitterionic"),
            ),
            (
                "summary",
                "Provide a concise structured summary of this livestock biosensor review paper.",
                ("livestock", "biosensor"),
            ),
        ]

        for label, prompt, expected_keywords in queries:
            res = client.post(
                "/api/chat",
                json={
                    "message": prompt,
                    "use_rag": True,
                    "use_mcp_tools": False,
                    "paper_ids": [paper_id],
                    "top_k": 5,
                },
            )
            assert res.status_code == 200, f"{label} failed: {res.text}"
            data = res.json()
            reply = data["reply"]
            sources = data["rag_sources"]

            assert len(reply.strip()) > 80, f"{label} reply too short: {reply}"
            assert "\\*\\*" not in reply, f"{label} leaked escaped bold markdown: {reply}"
            assert re.search(r"##+\s+", reply) or "**" in reply, (
                f"{label} lacks Markdown structure: {reply}"
            )
            assert re.search(r"p\.\s*[1-4]", reply), (
                f"{label} missing page citation '(..., p. X)': {reply}"
            )
            assert len(sources) >= 1, f"{label} returned no RAG sources"
            assert all(1 <= s["page_number"] <= 4 for s in sources)

            lowered = reply.lower()
            assert any(kw.lower() in lowered for kw in expected_keywords), (
                f"{label} missing expected technical keywords {expected_keywords}: {reply}"
            )

            if label == "comparison":
                assert "|" in reply and "---" in reply, (
                    f"Comparison query should render a Markdown table: {reply}"
                )
